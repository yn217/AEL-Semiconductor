// Trace bench for the AXI write arbiter evaluation RTL (REM-037, #205). It holds no expected values: it
// drives contract-honouring initiators and a target and prints the port values of every clock edge as
// one "TR" line, sampled 1 ns before the edge. tests/test_axi_write_arbiter_rtl_oracle.py turns the
// lines into the edges of examples/axi_write_arbiter/verif/axi_write_arbiter_oracle.py, which reads no
// RTL. Compiling examples/axi_write_arbiter/verif/axi_write_arbiter_sva.sv in as well binds the SVA
// module to the DUT, so its assertions run in the same simulation.
//
//   TR <rst_n> <s_awvalid> <s_awready> <s_awid0> <s_awid1> <s_awaddr0> <s_awaddr1>
//      <s_awlen0> <s_awlen1> <s_awsize0> <s_awsize1> <s_awburst0> <s_awburst1>
//      <s_wvalid> <s_wready> <s_wdata0> <s_wdata1> <s_wstrb0> <s_wstrb1> <s_wlast>
//      <s_bvalid> <s_bready> <s_bid> <s_bresp>
//      <m_awvalid> <m_awready> <m_awid> <m_awaddr> <m_awlen> <m_awsize> <m_awburst>
//      <m_wvalid> <m_wready> <m_wdata> <m_wstrb> <m_wlast> <m_bvalid> <m_bready> <m_bid> <m_bresp>
// Two-bit vectors print as two binary digits (index 1 first); the rest is hex.
// Scenario: +SCN=both|stall|early|wlast|bstall|maxlen|reset|violation, +SEED=<n>.
`timescale 1ns/100ps
module axi_write_arbiter_trace_tb;
  localparam int ID_W = 4, ADDR_W = 32, DATA_W = 32, STRB_W = 4;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;

  logic [1:0] s_awvalid = '0, s_awready, s_wvalid = '0, s_wready, s_wlast = '0, s_bvalid, s_bready = '0;
  logic [1:0][ID_W-1:0] s_awid = '0;
  logic [1:0][ADDR_W-1:0] s_awaddr = '0;
  logic [1:0][7:0] s_awlen = '0;
  logic [1:0][2:0] s_awsize = '0;
  logic [1:0][1:0] s_awburst = '0;
  logic [1:0][DATA_W-1:0] s_wdata = '0;
  logic [1:0][STRB_W-1:0] s_wstrb = '0;
  logic [ID_W-1:0] s_bid, m_awid, m_bid = '0;
  logic [1:0] s_bresp, m_bresp = '0, m_awburst;
  logic m_awvalid, m_awready = 0, m_wvalid, m_wready = 0, m_wlast, m_bvalid = 0, m_bready;
  logic [ADDR_W-1:0] m_awaddr;
  logic [7:0] m_awlen;
  logic [2:0] m_awsize;
  logic [DATA_W-1:0] m_wdata;
  logic [STRB_W-1:0] m_wstrb;

  axi_write_arbiter #(.ID_W(ID_W), .ADDR_W(ADDR_W), .DATA_W(DATA_W)) dut (.*);

  string scn = "both";
  int seed = 1;
  // Knobs, in percent per cycle.
  int start_pct = 30, early_pct = 0, aw_ready_pct = 70, w_ready_pct = 70, b_ready_pct = 80;
  int b_delay_max = 2, wvalid_pct = 80;
  bit force_max = 0, bad_last = 0, bad_bid = 0;

  // ---------------- initiators ----------------
  bit active [2], aw_done [2], wait_b [2];
  int len [2], sent [2], txn [2];
  logic aw_hs_q [2], w_hs_q [2], b_hs_q [2];
  logic m_aw_hs_q, m_w_hs_q, m_b_hs_q;
  // Sample 1 ns before each rising edge (edges at 5, 15, 25 ns). Reading the ports inside
  // @(posedge clk) would race with the DUT's flip-flops on the same edge. The handshakes seen here
  // are used by the initiators and the target at the next falling edge.
  initial begin
    #4;
    forever begin
      sample_edge();
      #10;
    end
  end

  task automatic sample_edge();
    $display("TR %0d %b %b %h %h %h %h %h %h %h %h %h %h %b %b %h %h %h %h %b %b %b %h %h %0d %0d %h %h %h %h %h %0d %0d %h %h %0d %0d %0d %h %h",
             rst_n, s_awvalid, s_awready, s_awid[0], s_awid[1], s_awaddr[0], s_awaddr[1],
             s_awlen[0], s_awlen[1], s_awsize[0], s_awsize[1], s_awburst[0], s_awburst[1],
             s_wvalid, s_wready, s_wdata[0], s_wdata[1], s_wstrb[0], s_wstrb[1], s_wlast,
             s_bvalid, s_bready, s_bid, s_bresp,
             m_awvalid, m_awready, m_awid, m_awaddr, m_awlen, m_awsize, m_awburst,
             m_wvalid, m_wready, m_wdata, m_wstrb, m_wlast, m_bvalid, m_bready, m_bid, m_bresp);
    for (int i = 0; i < 2; i++) begin
      aw_hs_q[i] = rst_n && s_awvalid[i] && s_awready[i];
      w_hs_q[i] = rst_n && s_wvalid[i] && s_wready[i];
      b_hs_q[i] = rst_n && s_bvalid[i] && s_bready[i];
    end
    m_aw_hs_q = rst_n && m_awvalid && m_awready;
    m_w_hs_q = rst_n && m_wvalid && m_wready;
    m_b_hs_q = rst_n && m_bvalid && m_bready;
  endtask

  function automatic int pick_len();
    int r;
    if (force_max) return 255;
    r = $urandom_range(0, 9);
    return r < 3 ? 0 : r < 6 ? 1 : r < 8 ? 3 : 7;
  endfunction

  task automatic reset_models();
    for (int i = 0; i < 2; i++) begin
      active[i] = 0; aw_done[i] = 0; wait_b[i] = 0; sent[i] = 0;
      aw_hs_q[i] = 0; w_hs_q[i] = 0; b_hs_q[i] = 0;
    end
    s_awvalid = '0; s_wvalid = '0; s_wlast = '0; s_bready = '0;
    t_state = 0; m_awready = 0; m_wready = 0; m_bvalid = 0;
    m_aw_hs_q = 0; m_w_hs_q = 0; m_b_hs_q = 0;
  endtask

  always @(negedge clk) if (rst_n) begin
    for (int i = 0; i < 2; i++) begin
      if (aw_hs_q[i]) begin
        aw_done[i] = 1; s_awvalid[i] = 0;
        // Payload is don't-care once accepted; change it so a register that
        // follows the input instead of holding the accepted AW is visible.
        s_awid[i] = ID_W'($urandom_range(0, 15));
        s_awaddr[i] = $urandom;
        s_awlen[i] = 8'($urandom_range(0, 255));
      end
      if (w_hs_q[i]) begin
        sent[i]++;
        s_wvalid[i] = 0;
        if (sent[i] == len[i] + 1) wait_b[i] = 1;
      end
      if (b_hs_q[i]) begin active[i] = 0; wait_b[i] = 0; s_bready[i] = 0; end
      if (!active[i] && $urandom_range(99) < start_pct) begin
        active[i] = 1; aw_done[i] = 0; wait_b[i] = 0; sent[i] = 0; txn[i]++;
        len[i] = pick_len();
        s_awvalid[i] = 1;
        s_awid[i] = ID_W'($urandom_range(0, 15));
        s_awaddr[i] = {8'(i), 8'(txn[i]), 16'h0000};
        s_awlen[i] = 8'(len[i]);
        s_awsize[i] = 3'd2;
        s_awburst[i] = 2'b01;
      end
      // W: present after AW acceptance, or early in some scenarios; hold while not ready.
      if (active[i] && !wait_b[i] && !s_wvalid[i] && (aw_done[i] || $urandom_range(99) < early_pct)
          && $urandom_range(99) < wvalid_pct) begin
        s_wvalid[i] = 1;
        s_wdata[i] = {8'(i), 8'(txn[i]), 16'(sent[i])};
        s_wstrb[i] = 4'(1 + $urandom_range(0, 14));
        s_wlast[i] = (sent[i] == len[i]);
        if (bad_last && len[i] >= 1 && sent[i] == len[i] - 1) s_wlast[i] = 1;
      end
      if (wait_b[i]) s_bready[i] = ($urandom_range(99) < b_ready_pct);
    end
  end

  // ---------------- target ----------------
  int t_state = 0, t_len, t_got, t_delay;
  logic [ID_W-1:0] t_id;
  always @(negedge clk) if (rst_n) begin
    case (t_state)
      0: begin
        if (m_aw_hs_q) begin
          t_state = 1; t_len = int'(m_awlen); t_id = m_awid; t_got = 0; m_awready = 0;
        end else m_awready = ($urandom_range(99) < aw_ready_pct);
      end
      default: ;
    endcase
    if (t_state == 1) begin
      if (m_w_hs_q) t_got++;
      if (t_got == t_len + 1) begin
        t_state = 2; m_wready = 0; t_delay = $urandom_range(0, b_delay_max);
      end else m_wready = ($urandom_range(99) < w_ready_pct);
    end
    if (t_state == 2) begin
      if (t_delay == 0) begin
        t_state = 3; m_bvalid = 1;
        m_bid = bad_bid ? t_id ^ 4'h5 : t_id;
        m_bresp = ($urandom_range(0, 1) == 0) ? 2'b00 : 2'b10;
      end else t_delay--;
    end else if (t_state == 3 && m_b_hs_q) begin
      t_state = 0; m_bvalid = 0;
    end
  end

  task automatic pulse_reset(int hold);
    @(negedge clk);
    rst_n = 0;
    reset_models();
    repeat (hold) @(negedge clk);
    rst_n = 1;
  endtask

  initial begin
    void'($value$plusargs("SCN=%s", scn));
    void'($value$plusargs("SEED=%d", seed));
    void'($urandom(seed));
    reset_models();
    repeat (3) @(negedge clk);
    rst_n = 1;
    case (scn)
      "both":   begin start_pct = 100; end                                     // VP-AWA-01/07
      "stall":  begin start_pct = 100; aw_ready_pct = 10; end                 // VP-AWA-02
      "early":  begin early_pct = 100; aw_ready_pct = 20; end                  // VP-AWA-03
      "wlast":  begin start_pct = 100; w_ready_pct = 15; early_pct = 50; end   // VP-AWA-04/05
      "bstall": begin start_pct = 100; b_ready_pct = 10; b_delay_max = 4; end  // VP-AWA-06
      "maxlen": begin start_pct = 100; force_max = 1; end                      // VP-AWA-09
      "reset":  begin start_pct = 60; early_pct = 30; end                      // VP-AWA-08
      "violation": begin start_pct = 100; bad_last = 1; bad_bid = 1; end       // VP-AWA-10
      default: $fatal(1, "unknown scenario");
    endcase
    if (scn == "reset") begin
      for (int k = 0; k < 12; k++) begin
        repeat ($urandom_range(5, 40)) @(negedge clk);
        pulse_reset($urandom_range(1, 3));
      end
    end
    repeat (scn == "maxlen" ? 1500 : 600) @(negedge clk);
    $display("END");
    $finish;
  end
endmodule
