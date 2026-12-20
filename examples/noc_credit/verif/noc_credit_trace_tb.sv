// Port-trace bench for the independent NoC credit oracle (L38, REM-050).
// This bench only drives stimulus and prints port values; it holds no expected
// values. tests/noc_credit_oracle.py judges the trace from the ports alone.
//
// One "E" line per clock edge, sampled before the edge's register updates:
//   E <cycle> <rst_n> <in_valid> <in_ready> <in_vc> <in_type0> <in_type1> <in_data0> <in_data1>
//     <out_valid> <out_ready> <out_vc> <out_type> <out_data> <credit_return> <credit_violation>
// Two-bit vectors print as two binary digits (index 1 first). Flit types:
// 0 head, 1 body, 2 tail, 3 single. Every flit's data is unique.
// Scenario from plusargs: +SCN=mix|starve|ready|gaps|single|reset|violation +SEED=<n>
`timescale 1ns/100ps
module noc_credit_trace_tb;
  localparam int C = 4, D_W = 64;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;

  logic [1:0] in_valid = '0, in_ready, in_vc = '0, credit_return = '0, credit_violation;
  logic [1:0][1:0] in_type = '0;
  logic [1:0][D_W-1:0] in_data = '0;
  logic out_valid, out_ready = 0, out_vc;
  logic [1:0] out_type;
  logic [D_W-1:0] out_data;

  noc_credit #(.C(C)) dut (.*);

  string scn = "mix";
  int seed = 1, cycle = 0;
  int start_pct = 60, gap_pct = 0, out_ready_pct = 80, drain_pct = 60, single_pct = 30;
  bit inject_return = 0;

  always @(posedge clk) begin
    $display("E %0d %0d %b %b %b %0d %0d %h %h %0d %0d %0d %0d %h %b %b",
             cycle, rst_n, in_valid, in_ready, in_vc, in_type[0], in_type[1], in_data[0], in_data[1],
             out_valid, out_ready, out_vc, out_type, out_data, credit_return, credit_violation);
    cycle++;
  end

  logic in_hs [2], out_hs;
  logic out_hs_vc;
  always @(posedge clk) begin
    for (int i = 0; i < 2; i++) in_hs[i] = rst_n && in_valid[i] && in_ready[i];
    out_hs = rst_n && out_valid && out_ready;
    out_hs_vc = out_vc;
  end

  // Initiator packets: VC fixed per packet, flits in order, optional gaps.
  bit busy [2];
  int remaining [2], flit_no [2], pkt [2];
  int occupancy [2];          // downstream VC buffer, drained into credit returns

  task automatic clear_models();
    for (int i = 0; i < 2; i++) begin
      busy[i] = 0; in_hs[i] = 0; occupancy[i] = 0;
    end
    in_valid = '0; credit_return = '0; out_ready = 0; out_hs = 0;
  endtask

  always @(negedge clk) if (rst_n) begin
    for (int i = 0; i < 2; i++) begin
      if (in_hs[i]) begin
        in_valid[i] = 0;
        flit_no[i]++;
        remaining[i]--;
        if (remaining[i] == 0) busy[i] = 0;
      end
      if (!busy[i] && $urandom_range(99) < start_pct) begin
        busy[i] = 1;
        pkt[i]++;
        flit_no[i] = 0;
        remaining[i] = ($urandom_range(99) < single_pct) ? 1 : 2 + $urandom_range(0, 2);
        in_vc[i] = 1'($urandom_range(0, 1));
      end
      if (busy[i] && !in_valid[i] && $urandom_range(99) >= gap_pct) begin
        in_valid[i] = 1;
        if (remaining[i] == 1 && flit_no[i] == 0) in_type[i] = 2'd3;
        else if (flit_no[i] == 0) in_type[i] = 2'd0;
        else if (remaining[i] == 1) in_type[i] = 2'd2;
        else in_type[i] = 2'd1;
        in_data[i] = {8'(i), 8'(in_vc[i]), 16'(pkt[i]), 16'(flit_no[i]), 16'($urandom)};
      end
    end
    // downstream: accepted flits occupy the VC buffer; draining returns a credit
    if (out_hs) occupancy[out_hs_vc]++;
    for (int v = 0; v < 2; v++) begin
      credit_return[v] = 0;
      if (occupancy[v] > 0 && $urandom_range(99) < drain_pct) begin
        credit_return[v] = 1;
        occupancy[v]--;
      end
    end
    if (inject_return && cycle > 150 && occupancy[1] == 0 && !credit_return[1]) begin
      // VP-NOC-11: a return with nothing outstanding (the VC may hold C credits).
      credit_return[1] = 1;
      inject_return = 0;
    end
    out_ready = ($urandom_range(99) < out_ready_pct);
  end

  task automatic pulse_reset(int hold);
    @(negedge clk);
    rst_n = 0;
    clear_models();
    repeat (hold) @(negedge clk);
    rst_n = 1;
  endtask

  initial begin
    void'($value$plusargs("SCN=%s", scn));
    void'($value$plusargs("SEED=%d", seed));
    void'($urandom(seed));
    clear_models();
    repeat (3) @(negedge clk);
    rst_n = 1;
    case (scn)
      "mix":    begin end
      "starve": begin start_pct = 90; drain_pct = 8; end                     // VP-NOC-02/03/04/05/07
      "ready":  begin start_pct = 90; out_ready_pct = 15; end                // VP-NOC-06/08
      "gaps":   begin start_pct = 90; gap_pct = 70; end                      // VP-NOC-07
      "single": begin start_pct = 90; single_pct = 90; end                   // VP-NOC-09/10
      "reset":  begin start_pct = 80; drain_pct = 30; end                    // VP-NOC-01
      "violation": begin inject_return = 1; drain_pct = 80; end              // VP-NOC-11
      default: $fatal(1, "unknown scenario");
    endcase
    if (scn == "reset")
      for (int k = 0; k < 12; k++) begin
        repeat ($urandom_range(5, 40)) @(negedge clk);
        pulse_reset($urandom_range(1, 3));
      end
    repeat (600) @(negedge clk);
    // drain: finish open packets, no new ones, everything delivered and returned
    start_pct = 0; gap_pct = 0; out_ready_pct = 100; drain_pct = 100;
    repeat (80) @(negedge clk);
    $display("END %0d", cycle);
    $finish;
  end
endmodule
