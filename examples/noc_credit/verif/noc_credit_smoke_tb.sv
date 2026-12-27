// Minimal smoke bench for the M5 NoC credit / packet lock evaluation fixture.
// Not the independent gold. The oracle keeps, per output VC, a downstream
// occupancy ledger (sent minus returned), per source the flits pushed and not
// yet sent, the packet owner and the round-robin pointer, all from external
// handshakes. It checks credit gating with same-edge returns, output hold,
// packet lock without interleave, tail-only release, per-source order without
// loss or duplication and reset with packets in flight (VP-NOC-01..10 at smoke
// depth), plus one directed return at full credit (VP-NOC-11).
`timescale 1ns/100ps
module noc_credit_smoke_tb;
  localparam int C = 4, D_W = 64;
  localparam logic [1:0] HEAD = 2'd0, BODY = 2'd1, TAIL = 2'd2, SINGLE = 2'd3;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;

  logic [1:0] in_valid, in_ready, in_vc, credit_return, credit_violation;
  logic [1:0][1:0] in_type;
  logic [1:0][D_W-1:0] in_data;
  logic out_valid, out_ready, out_vc;
  logic [1:0] out_type;
  logic [D_W-1:0] out_data;

  noc_credit dut (.*);

  int errors = 0;
  task automatic fail(string msg);
    errors++;
    $display("FAIL t=%0t %s", $time, msg);
  endtask

  // Flit tag: [63:56] source, [55:40] packet number, [39:32] flit index.
  function automatic logic [D_W-1:0] tag(int s, int pkt, int idx);
    return {8'(s), 16'(pkt), 8'(idx), 32'($urandom)};
  endfunction

  // ---------------- input models (one packet generator per source) ----------------
  bit gen_enable = 1;
  int g_len [4], g_idx [4], g_pkt [4];     // current packet being pushed
  // Oracle copy of each source FIFO: type and tag of flits pushed, not yet sent.
  localparam int QMAX = 8;
  logic [1:0] q_type [4][QMAX];
  logic [D_W-1:0] q_data [4][QMAX];
  int q_n [4];
  int choose [2];                          // VC driven by each input this cycle

  // ---------------- downstream model ----------------
  int occ [2];                             // flits sent and not yet returned
  bit inject_bad_return;
  int traffic_cycles = 0;

  // ---------------- oracle ----------------
  bit o_owner_valid;
  int o_owner;
  int o_owner_next_idx;
  int o_rr;
  bit o_pending;
  int o_pending_src;
  bit stalled;
  logic stalled_vc;
  logic [1:0] stalled_type;
  logic [D_W-1:0] stalled_data;
  int sent_since_reset [2];
  int completed, violations;
  bit prev_tail;
  int prev_tail_src;

  // coverage
  int cov_exhaust, cov_zero_return, cov_same_vc, cov_cross_vc, cov_hold_contest,
      cov_owner_wait, cov_tail_stall, cov_next_after_tail, cov_single_contest, cov_reset_mid,
      cov_full_c;

  function automatic void reset_models();
    for (int s = 0; s < 4; s++) begin
      g_len[s] = 0; g_idx[s] = 0;
      q_n[s] = 0;
    end
    occ[0] = 0; occ[1] = 0;
    o_owner_valid = 0; o_rr = 0; o_pending = 0; stalled = 0; prev_tail = 0;
    sent_since_reset[0] = 0; sent_since_reset[1] = 0;
  endfunction

  function automatic bit eligible(int s);
    return q_n[s] != 0 && (q_type[s][0] == HEAD || q_type[s][0] == SINGLE)
           && occ[s % 2] < C;
  endfunction

  always @(negedge clk) begin
    if (!rst_n) begin
      in_valid = 0; out_ready = 0; credit_return = 0;
    end else begin
      traffic_cycles++;
      for (int i = 0; i < 2; i++) begin
        int s;
        choose[i] = $urandom_range(0, 1);
        s = i * 2 + choose[i];
        if (g_idx[s] == g_len[s] && gen_enable) begin      // start the next packet
          int r;
          r = $urandom_range(0, 3);
          g_len[s] = r == 0 ? 1 : r + 1;
          g_idx[s] = 0;
          g_pkt[s]++;
        end
        in_valid[i] = g_idx[s] < g_len[s] && $urandom_range(0, 3) != 0;
        in_vc[i] = 1'(choose[i]);
        in_type[i] = g_len[s] == 1 ? SINGLE : g_idx[s] == 0 ? HEAD
                   : g_idx[s] == g_len[s] - 1 ? TAIL : BODY;
        in_data[i] = tag(s, g_pkt[s], g_idx[s]);
      end
      out_ready = $urandom_range(0, 2) != 0;
      for (int v = 0; v < 2; v++)
        // Fill the credit windows before allowing returns, so the full-credit
        // boundary is exercised independently of the simulator's random stream.
        credit_return[v] = traffic_cycles > 100 && occ[v] > 0 && $urandom_range(0, 2) == 0;
      if (inject_bad_return) credit_return = 2'b01;
    end
  end

  always @(posedge clk) begin
    bit accept;
    int src, cands;
    if (!rst_n) begin
      if (in_ready != 0 || out_valid) fail("handshake signal active during reset");
      if (credit_violation != 0) fail("credit violation during reset");
    end else begin
      accept = out_valid && out_ready;
      src = int'(out_data[63:56]);

      // ---- output hold while stalled (REQ-NOC-006) ----
      if (stalled && (!out_valid || out_vc != stalled_vc || out_type != stalled_type
                      || out_data != stalled_data))
        fail("output valid, VC or payload changed before acceptance");
      stalled = out_valid && !out_ready;
      stalled_vc = out_vc; stalled_type = out_type; stalled_data = out_data;

      // ---- coverage before the edge ----
      cands = 0;
      for (int s = 0; s < 4; s++) if (eligible(s)) cands++;
      for (int v = 0; v < 2; v++) begin
        if (occ[v] == C) begin
          bit waiting;
          waiting = 0;
          for (int s = v; s < 4; s += 2) if (q_n[s] != 0) waiting = 1;
          if (waiting) cov_exhaust++;
          if (waiting && credit_return[v]) cov_zero_return++;
        end
        if (accept && out_vc == 1'(v) && credit_return[v]) cov_same_vc++;
        if (accept && out_vc == 1'(v) && credit_return[1 - v] && !credit_return[v]) cov_cross_vc++;
      end
      if (out_valid && !out_ready && !o_owner_valid && cands > 1) cov_hold_contest++;
      if (o_owner_valid && !out_valid) begin
        for (int s = 0; s < 4; s++) if (s != o_owner && eligible(s)) begin
          cov_owner_wait++;
          break;
        end
      end
      if (out_valid && out_type == TAIL && !out_ready) cov_tail_stall++;

      // ---- credit gating (VP-NOC-02/03) ----
      if (out_valid && occ[out_vc] >= C) fail($sformatf("flit offered on VC %0d with no credit", out_vc));

      // ---- arbitration and packet lock (REQ-NOC-003/004/005) ----
      if (out_valid) begin
        if (src > 3 || q_n[src] == 0 || out_data != q_data[src][0] || out_type != q_type[src][0])
          fail("output flit is not the next flit of its source");
        else if (out_vc != 1'(src % 2)) fail("output VC differs from the source VC");
        else if (o_owner_valid) begin
          if (src != o_owner) fail("flit from another packet interleaved with the owner's packet");
        end else if (o_pending) begin
          if (src != o_pending_src) fail("presented choice switched before acceptance");
        end else begin
          int want;
          want = -1;
          for (int k = 3; k >= 0; k--) if (eligible((o_rr + k) % 4)) want = (o_rr + k) % 4;
          if (src != want) fail($sformatf("round robin chose source %0d, expected %0d", src, want));
          if (out_type != HEAD && out_type != SINGLE) fail("packet started with a body or tail flit");
        end
      end
      if (!o_owner_valid && !out_valid && cands != 0 && !o_pending)
        fail("an eligible packet was not offered");

      // ---- apply the edge ----
      if (accept && src <= 3) begin
        if (!o_owner_valid && cands > 1 && out_type == SINGLE) cov_single_contest++;
        if (prev_tail && src != prev_tail_src && (out_type == HEAD || out_type == SINGLE)) cov_next_after_tail++;
        for (int j = 1; j < QMAX; j++) begin
          q_type[src][j - 1] = q_type[src][j];
          q_data[src][j - 1] = q_data[src][j];
        end
        q_n[src]--;
        occ[out_vc]++;
        sent_since_reset[out_vc]++;
        if (occ[out_vc] == C && sent_since_reset[out_vc] == C) cov_full_c++;  // VP-NOC-01
        if (out_type == HEAD) begin
          o_owner_valid = 1;
          o_owner = src;
        end
        if (out_type == TAIL || out_type == SINGLE) begin
          o_owner_valid = 0;
          o_rr = (src + 1) % 4;
          completed++;
        end
        o_pending = 0;
      end else if (out_valid && !o_owner_valid) begin
        o_pending = 1;
        o_pending_src = src;
      end
      prev_tail = accept && out_type == TAIL;
      prev_tail_src = src;
      for (int v = 0; v < 2; v++) begin
        if (credit_violation[v] != (credit_return[v] && occ[v] == 0 && !(accept && out_vc == 1'(v))))
          fail($sformatf("credit violation flag on VC %0d does not match the environment", v));
        if (credit_violation[v]) violations++;
        else if (credit_return[v]) occ[v]--;
      end
      for (int i = 0; i < 2; i++)
        if (in_valid[i] && in_ready[i]) begin
          int s;
          s = i * 2 + int'(in_vc[i]);
          if (q_n[s] == QMAX) fail("input accepted more flits than the FIFO can hold");
          else begin
            q_type[s][q_n[s]] = in_type[i];
            q_data[s][q_n[s]] = in_data[i];
            q_n[s]++;
          end
          g_idx[s]++;
        end
    end
  end

  initial begin
    reset_models();
    inject_bad_return = 0;
    in_valid = 0; out_ready = 0; credit_return = 0;
    repeat (3) @(negedge clk);
    rst_n = 1;
    repeat (4000) @(posedge clk);

    // Reset with a packet locked (VP-NOC-01 / REQ-NOC-006).
    begin
      int guard;
      guard = 0;
      while (!(o_owner_valid && q_n[o_owner] != 0) && guard < 2000) begin
        @(negedge clk);
        guard++;
      end
      if (guard == 2000) fail("no locked packet to reset");
      else cov_reset_mid++;
      @(negedge clk);
      rst_n = 0;
      reset_models();
      repeat (2) @(negedge clk);
      rst_n = 1;
    end
    repeat (2000) @(posedge clk);

    // Drain, then one return at full credit (VP-NOC-11).
    gen_enable = 0;
    repeat (2000) @(posedge clk);
    if (o_owner_valid || occ[0] != 0 || occ[1] != 0) fail("traffic did not drain");
    for (int s = 0; s < 4; s++) if (q_n[s] != 0) fail("flits left in an input FIFO");
    @(negedge clk);
    inject_bad_return = 1;
    @(negedge clk);
    inject_bad_return = 0;
    repeat (5) @(posedge clk);
    if (violations != 1) fail("return at full credit was not flagged once");

    if (cov_exhaust == 0 || cov_zero_return == 0 || cov_same_vc == 0 || cov_cross_vc == 0
        || cov_hold_contest == 0 || cov_owner_wait == 0 || cov_tail_stall == 0
        || cov_next_after_tail == 0 || cov_single_contest == 0 || cov_reset_mid == 0 || cov_full_c == 0)
      fail("a minimum pattern was not exercised");
    $display("SUMMARY completed=%0d full_c=%0d exhaust=%0d zero_return=%0d same_vc=%0d cross_vc=%0d hold_contest=%0d owner_wait=%0d tail_stall=%0d next_after_tail=%0d single_contest=%0d reset_mid=%0d violations=%0d errors=%0d",
             completed, cov_full_c, cov_exhaust, cov_zero_return, cov_same_vc, cov_cross_vc,
             cov_hold_contest, cov_owner_wait, cov_tail_stall, cov_next_after_tail,
             cov_single_contest, cov_reset_mid, violations, errors);
    if (errors == 0) $display("PASS");
    else $fatal(1, "noc_credit smoke test failed");
    $finish;
  end
endmodule
