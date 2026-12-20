// Port-level SVA for the NoC credit evaluation fixture (L38, REM-050).
// Bound to noc_credit; uses ports only, never FIFOs, owner or credit counters.
// A failure prints "SVA_FAIL <name> <time>" and the run continues, so the
// oracle can report it next to its own checkpoints.
`timescale 1ns/100ps
module noc_credit_port_sva #(parameter int D_W = 64) (
  input logic clk, rst_n,
  input logic out_valid, out_ready, out_vc,
  input logic [1:0] out_type, in_ready, credit_return, credit_violation,
  input logic [D_W-1:0] out_data
);
  // REQ-NOC-002/006: output VC, type and payload held while stalled.
  a_out_hold: assert property (@(posedge clk) disable iff (!rst_n)
      (out_valid && !out_ready) |=> (out_valid && $stable(out_vc) && $stable(out_type) && $stable(out_data)))
    else $display("SVA_FAIL a_out_hold %0t", $time);
  // REQ-NOC-004: inside a packet only body/tail are accepted; outside it only head/single.
  // in_packet is derived from accepted output flits only.
  logic in_packet;
  always_ff @(posedge clk)
    if (!rst_n) in_packet <= 1'b0;
    else if (out_valid && out_ready)
      in_packet <= (out_type == 2'd0) || (in_packet && out_type == 2'd1);
  a_packet_types: assert property (@(posedge clk) disable iff (!rst_n)
      (out_valid && out_ready) |-> (in_packet ? (out_type == 2'd1 || out_type == 2'd2)
                                              : (out_type == 2'd0 || out_type == 2'd3)))
    else $display("SVA_FAIL a_packet_types %0t", $time);
  // REQ-NOC-002: a violation is only flagged for a return on that VC.
  a_flag_with_return: assert property (@(posedge clk) (credit_violation & ~credit_return) == 2'b00)
    else $display("SVA_FAIL a_flag_with_return %0t", $time);
  // REQ-NOC-001: nothing is offered while reset is asserted.
  a_reset_quiet: assert property (@(posedge clk) !rst_n |-> (!out_valid && in_ready == 2'b00))
    else $display("SVA_FAIL a_reset_quiet %0t", $time);
endmodule

bind noc_credit noc_credit_port_sva u_port_sva (.*);
