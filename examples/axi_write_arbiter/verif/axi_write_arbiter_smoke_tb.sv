// Minimal smoke bench for the M3 AXI write arbiter evaluation fixture.
// Not the independent gold: a ledger built only from external handshakes
// checks AW arbitration and hold, W routing after AW, beat counting with WLAST
// stalls, B routing, round-robin order and reset in each transaction phase
// (VP-AWA-01..09 at smoke depth). Environment violations (VP-AWA-10) are not
// injected.
`timescale 1ns/100ps
module axi_write_arbiter_smoke_tb;
  localparam int ID_W = 4, ADDR_W = 32, DATA_W = 32, STRB_W = 4;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;

  logic [1:0] s_awvalid, s_awready, s_wvalid, s_wready, s_wlast, s_bvalid, s_bready;
  logic [1:0][ID_W-1:0] s_awid;
  logic [1:0][ADDR_W-1:0] s_awaddr;
  logic [1:0][7:0] s_awlen;
  logic [1:0][2:0] s_awsize;
  logic [1:0][1:0] s_awburst;
  logic [1:0][DATA_W-1:0] s_wdata;
  logic [1:0][STRB_W-1:0] s_wstrb;
  logic [ID_W-1:0] s_bid, m_awid, m_bid;
  logic [1:0] s_bresp, m_bresp, m_awburst;
  logic m_awvalid, m_awready, m_wvalid, m_wready, m_wlast, m_bvalid, m_bready;
  logic [ADDR_W-1:0] m_awaddr;
  logic [7:0] m_awlen;
  logic [2:0] m_awsize;
  logic [DATA_W-1:0] m_wdata;
  logic [STRB_W-1:0] m_wstrb;

  axi_write_arbiter #(.ID_W(ID_W), .ADDR_W(ADDR_W), .DATA_W(DATA_W)) dut (.*);

  int errors = 0;
  task automatic fail(string msg);
    errors++;
    $display("FAIL t=%0t %s", $time, msg);
  endtask

  // ---------------- initiator models ----------------
  bit gen_enable = 1;          // start new transactions
  int gen_odds = 20;           // 1 in gen_odds chance per cycle to start one
  int ini_phase [2];           // 0 idle, 1 issuing AW/W, 2 waiting for B
  bit ini_aw_done [2], ini_early [2], ini_w_on [2];
  int ini_len [2], ini_sent [2], ini_txn [2];
  logic [ID_W-1:0] ini_id [2];
  bit force_max [2];           // next transaction uses LEN=255

  function automatic logic [DATA_W-1:0] beat_data(int i, int txn, int beat);
    return {8'(i), 8'(txn), 16'(beat)};
  endfunction

  function automatic int pick_len(int i);
    int r;
    if (force_max[i]) return 255;
    r = $urandom_range(0, 9);
    return r < 3 ? 0 : r < 6 ? 1 : r < 8 ? 3 : 15;
  endfunction

  // ---------------- target model ----------------
  int t_phase;                 // 0 waiting AW, 1 receiving W, 2 B delay, 3 B valid
  int t_delay;
  logic [ID_W-1:0] t_id;
  logic [1:0] t_resp;

  // ---------------- ledger (independent of DUT internals) ----------------
  bit led_busy, led_aw_sent, led_w_done;
  int led_owner, led_beats, led_txn;
  logic [ID_W-1:0] led_id;
  logic [ADDR_W-1:0] led_addr;
  logic [7:0] led_len;
  logic [2:0] led_size;
  logic [1:0] led_burst;
  int rr_expected = 0;
  // VALID presented but not accepted must stay presented with the same payload.
  bit aw_stalled, w_stalled;
  logic [ADDR_W+ID_W+8-1:0] aw_stalled_payload;
  logic [DATA_W+1-1:0] w_stalled_payload;
  int completed [2];
  int last_grant = -1;
  bit last_grant_contested = 0;

  // coverage of the minimum patterns
  int cov_solo_other, cov_both_aw, cov_aw_stall_other, cov_early_w, cov_w_stall_other, cov_last_stall,
      cov_b_stall_other, cov_len0, cov_len_multi, cov_len_max;
  int cov_reset [3];

  function automatic void reset_models();
    for (int i = 0; i < 2; i++) begin
      ini_phase[i] = 0; ini_aw_done[i] = 0; ini_w_on[i] = 0; ini_sent[i] = 0;
    end
    t_phase = 0;
    led_busy = 0; led_aw_sent = 0; led_w_done = 0; led_beats = 0;
    rr_expected = 0;
    aw_stalled = 0; w_stalled = 0;
    last_grant = -1;
  endfunction

  // Drive inputs between clock edges.
  always @(negedge clk) begin
    for (int i = 0; i < 2; i++) begin
      if (!rst_n) begin
        s_awvalid[i] = 0; s_wvalid[i] = 0; s_bready[i] = 0;
        continue;
      end
      if (ini_phase[i] == 0 && gen_enable && $urandom_range(1, gen_odds) == 1) begin
        ini_phase[i] = 1;
        ini_txn[i]++;
        ini_id[i] = ID_W'($urandom);
        ini_len[i] = pick_len(i);
        force_max[i] = 0;
        ini_sent[i] = 0;
        ini_aw_done[i] = 0;
        ini_early[i] = $urandom_range(0, 1) != 0;
        ini_w_on[i] = 0;
      end
      s_awvalid[i] = (ini_phase[i] == 1) && !ini_aw_done[i];
      s_awid[i] = ini_id[i];
      s_awaddr[i] = ADDR_W'({i[3:0], ini_txn[i][11:0], 16'h0});
      s_awlen[i] = 8'(ini_len[i]);
      s_awsize[i] = 3'd2;
      s_awburst[i] = 2'b01;   // INCR
      // W may be presented before AW is accepted (VP-AWA-03); once valid it is held.
      if (ini_phase[i] == 1 && ini_sent[i] <= ini_len[i] && !ini_w_on[i]
          && (ini_aw_done[i] || ini_early[i]) && $urandom_range(0, 2) != 0)
        ini_w_on[i] = 1;
      s_wvalid[i] = ini_w_on[i];
      s_wdata[i] = beat_data(i, ini_txn[i], ini_sent[i]);
      s_wstrb[i] = 4'hf;
      s_wlast[i] = (ini_sent[i] == ini_len[i]);
      s_bready[i] = (ini_phase[i] == 2) && $urandom_range(0, 2) != 0;
    end
    m_awready = rst_n && $urandom_range(0, 2) == 0;
    m_wready = rst_n && $urandom_range(0, 1) == 0;   // also offered before AW (VP-AWA-03)
    m_bvalid = rst_n && t_phase == 3;
    m_bid = t_id;
    m_bresp = t_resp;
  end

  // Sample handshakes at the clock edge.
  always @(posedge clk) begin
    logic [1:0] aw_hs, w_hs, b_hs;
    bit m_aw_hs, m_w_hs, m_b_hs;
    if (!rst_n) begin
      if (s_awready != 0 || m_awvalid || s_wready != 0 || m_wvalid || s_bvalid != 0 || m_bready)
        fail("handshake signal active during reset");
    end else begin
      aw_hs = s_awvalid & s_awready;
      w_hs = s_wvalid & s_wready;
      b_hs = s_bvalid & s_bready;
      m_aw_hs = m_awvalid && m_awready;
      m_w_hs = m_wvalid && m_wready;
      m_b_hs = m_bvalid && m_bready;

      // ---- target-side VALID hold (OPC-D07: presented is not accepted) ----
      if (aw_stalled && (!m_awvalid || {m_awaddr, m_awid, m_awlen} != aw_stalled_payload))
        fail("target AWVALID or payload changed before AWREADY");
      if (w_stalled && (!m_wvalid || {m_wdata, m_wlast} != w_stalled_payload))
        fail("target WVALID, data or WLAST changed before WREADY");
      aw_stalled = m_awvalid && !m_awready;
      aw_stalled_payload = {m_awaddr, m_awid, m_awlen};
      w_stalled = m_wvalid && !m_wready;
      w_stalled_payload = {m_wdata, m_wlast};

      // ---- coverage ----
      if (s_awvalid == 2'b11 && !led_busy) cov_both_aw++;
      if (m_awvalid && !m_awready && s_awvalid[1 - led_owner]) cov_aw_stall_other++;
      if (led_busy && !led_aw_sent && s_wvalid[led_owner]) cov_early_w++;
      if (m_wvalid && !m_wready && s_wvalid[1 - led_owner]) cov_w_stall_other++;
      if (m_wvalid && m_wlast && !m_wready) cov_last_stall++;
      if (led_w_done && !m_b_hs && s_awvalid != 0) cov_b_stall_other++;

      // ---- AW in (REQ-AWA-001, VP-AWA-01) ----
      if (led_busy && s_awready != 0) fail("AWREADY while a transaction is outstanding");
      if (s_awready == 2'b11) fail("AWREADY to both initiators");
      if ((s_awready & ~s_awvalid) != 0 && s_awvalid != 0)
        fail("AWREADY to an initiator without a request while another requests");
      if (aw_hs != 0) begin
        int g, want;
        g = aw_hs[1] ? 1 : 0;
        want = s_awvalid == 2'b11 ? rr_expected : g;
        if (g != want) fail($sformatf("granted %0d, round robin expects %0d", g, want));
        if (s_awvalid == 2'b11 && last_grant_contested && last_grant == g)
          fail("same initiator granted twice in a row while both requested");
        if (s_awvalid != 2'b11 && g != rr_expected) cov_solo_other++;
        last_grant = g;
        last_grant_contested = (s_awvalid == 2'b11);
        led_busy = 1; led_aw_sent = 0; led_w_done = 0; led_beats = 0;
        led_owner = g; led_txn = ini_txn[g];
        led_id = s_awid[g]; led_addr = s_awaddr[g]; led_len = s_awlen[g];
        led_size = s_awsize[g]; led_burst = s_awburst[g];
        ini_aw_done[g] = 1;
      end

      // ---- AW out (REQ-AWA-002, VP-AWA-02) ----
      if (m_awvalid) begin
        if (!led_busy || led_aw_sent || aw_hs != 0) fail("target AW without a pending transaction");
        else if (m_awid != led_id || m_awaddr != led_addr || m_awlen != led_len
                 || m_awsize != led_size || m_awburst != led_burst)
          fail("target AW payload differs from the accepted AW");
      end
      if (m_aw_hs) begin
        led_aw_sent = 1;
        t_phase = 1; t_id = m_awid;
      end

      // ---- W (REQ-AWA-003/004, VP-AWA-03/04/05/09) ----
      for (int i = 0; i < 2; i++)
        if (s_wready[i] && !(led_busy && led_owner == i && led_aw_sent && !led_w_done))
          fail($sformatf("WREADY to initiator %0d outside its W phase", i));
      if (w_hs != 0 || m_w_hs) begin
        if (w_hs != (m_w_hs ? 2'(1 << led_owner) : 2'b00))
          fail("initiator and target W handshakes differ");
        else if (m_wdata != beat_data(led_owner, led_txn, led_beats) || m_wstrb != 4'hf)
          fail("W data out of order or from the wrong initiator");
        if (m_wlast != (led_beats == int'(led_len))) fail("WLAST does not match AWLEN");
        if (t_phase != 1) fail("target received W outside its W phase");
        led_beats++;
        ini_sent[led_owner]++;
        ini_w_on[led_owner] = 0;
        if (led_beats == int'(led_len) + 1) begin
          led_w_done = 1;
          ini_phase[led_owner] = 2;
          t_phase = 2; t_delay = $urandom_range(0, 4);
          t_resp = $urandom_range(0, 1) != 0 ? 2'b00 : 2'b10;
        end
      end

      // ---- B (REQ-AWA-005/006, VP-AWA-06/07) ----
      for (int i = 0; i < 2; i++)
        if (s_bvalid[i] && !(led_w_done && led_owner == i)) fail($sformatf("BVALID to initiator %0d", i));
      if (s_bvalid != 0 && (s_bid != m_bid || s_bresp != m_bresp)) fail("B payload not forwarded");
      if (b_hs != 0 || m_b_hs) begin
        if (b_hs != (m_b_hs ? 2'(1 << led_owner) : 2'b00)) fail("initiator and target B handshakes differ");
        if (m_bid != led_id) fail("BID does not match the stored AWID");
        if (led_len == 0) cov_len0++;
        else if (led_len == 255) cov_len_max++;
        else cov_len_multi++;
        completed[led_owner]++;
        rr_expected = 1 - led_owner;
        ini_phase[led_owner] = 0;
        led_busy = 0; led_aw_sent = 0; led_w_done = 0;
        t_phase = 0;
      end
      if (t_phase == 2) begin
        if (t_delay == 0) t_phase = 3; else t_delay--;
      end
    end
  end

  task automatic do_reset(int cycles);
    @(negedge clk);
    rst_n = 0;
    reset_models();
    repeat (cycles) @(negedge clk);
    rst_n = 1;
  endtask

  // Reset while the ledger is in a given phase (VP-AWA-08).
  task automatic reset_in_phase(int which);
    int guard;
    guard = 0;
    while (guard < 5000) begin
      @(negedge clk);
      if (which == 0 && led_busy && !led_aw_sent) break;
      if (which == 1 && led_aw_sent && !led_w_done && led_beats > 0) break;
      if (which == 2 && led_w_done) break;
      guard++;
    end
    if (guard == 5000) begin
      fail($sformatf("phase %0d not reached for reset", which));
      return;
    end
    cov_reset[which]++;
    rst_n = 0;
    reset_models();
    repeat (2) @(negedge clk);
    rst_n = 1;
  endtask

  initial begin
    reset_models();
    s_awvalid = 0; s_wvalid = 0; s_bready = 0;
    repeat (3) @(negedge clk);
    rst_n = 1;

    // Light load: single requests, including from the initiator the pointer does not favour.
    repeat (2000) @(posedge clk);
    gen_odds = 1;
    repeat (3000) @(posedge clk);
    force_max[0] = 1;
    force_max[1] = 1;
    repeat (3000) @(posedge clk);

    for (int which = 0; which < 3; which++) begin
      reset_in_phase(which);
      repeat (300) @(posedge clk);
    end

    // Drain: no new transactions, everything outstanding completes.
    gen_enable = 0;
    repeat (3000) @(posedge clk);
    if (led_busy) fail("transaction did not complete after traffic stopped");

    if (completed[0] < 20 || completed[1] < 20) fail("too few completed transactions");
    if (cov_solo_other == 0 || cov_both_aw == 0 || cov_aw_stall_other == 0 || cov_early_w == 0 || cov_w_stall_other == 0
        || cov_last_stall == 0 || cov_b_stall_other == 0 || cov_len0 == 0 || cov_len_multi == 0
        || cov_len_max == 0 || cov_reset[0] == 0 || cov_reset[1] == 0 || cov_reset[2] == 0)
      fail("a minimum pattern was not exercised");
    $display("SUMMARY completed0=%0d completed1=%0d solo_other=%0d both_aw=%0d aw_stall_other=%0d early_w=%0d w_stall_other=%0d last_stall=%0d b_stall_other=%0d len0=%0d len_multi=%0d len_max=%0d resets=%0d/%0d/%0d errors=%0d",
             completed[0], completed[1], cov_solo_other, cov_both_aw, cov_aw_stall_other, cov_early_w,
             cov_w_stall_other, cov_last_stall, cov_b_stall_other, cov_len0, cov_len_multi,
             cov_len_max, cov_reset[0], cov_reset[1], cov_reset[2], errors);
    if (errors == 0) $display("PASS");
    else $fatal(1, "axi_write_arbiter smoke test failed");
    $finish;
  end
endmodule
