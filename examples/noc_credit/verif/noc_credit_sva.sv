// SVA for noc_credit (REQ-NOC-002/004/005/006). Evaluation fixture; NOT yet compiled or run
// with any tool. Bind: bind noc_credit noc_credit_sva #(.C(C)) u_sva (.*, .credit(credit),
// .owner_valid(owner_valid), .owner_src(owner_src));
`timescale 1ns/100ps
module noc_credit_sva #(
  parameter int C = 4,
  localparam int CR_W = $clog2(C + 1)
) (
  input logic clk, rst_n,
  input logic out_valid, out_ready, out_vc,
  input logic [1:0] out_type,
  input logic [63:0] out_data,
  input logic [1:0] credit_return, credit_violation,
  input logic [1:0][CR_W-1:0] credit,
  input logic owner_valid,
  input logic [1:0] owner_src
);
  wire accept = out_valid && out_ready;

  // REQ-NOC-001: reset restores credit C and no owner.
  a_reset: assert property (@(posedge clk) !rst_n |=> credit[0] == C && credit[1] == C && !owner_valid);

  // REQ-NOC-002: credit stays within 0..C; a send needs pre-edge credit.
  a_range: assert property (@(posedge clk) disable iff (!rst_n) credit[0] <= C && credit[1] <= C);
  a_send_needs_credit: assert property (@(posedge clk) disable iff (!rst_n) out_valid |-> credit[out_vc] != 0);

  // REQ-NOC-002: per-VC update post = pre - sent + returned (legal cases).
  for (genvar v = 0; v < 2; v++) begin : g_vc
    wire sent = accept && out_vc == 1'(v);
    a_update: assert property (@(posedge clk) disable iff (!rst_n)
      !credit_violation[v] |=> credit[v] == $past(credit[v]) - CR_W'(sent) + CR_W'(credit_return[v]));
    a_flag_overflow: assert property (@(posedge clk) disable iff (!rst_n)
      (credit_return[v] && !sent && credit[v] == C) |-> credit_violation[v]);
  end

  // REQ-NOC-003/006: output payload and VC held while stalled.
  a_hold: assert property (@(posedge clk) disable iff (!rst_n)
    out_valid && !out_ready |=> out_valid && $stable(out_data) && $stable(out_type) && $stable(out_vc));

  // REQ-NOC-004: owner is set by an accepted head and kept until an accepted tail.
  a_owner_set: assert property (@(posedge clk) disable iff (!rst_n) accept && out_type == 2'd0 |=> owner_valid);
  a_owner_keep: assert property (@(posedge clk) disable iff (!rst_n)
    owner_valid && !(accept && out_type == 2'd2) |=> owner_valid && $stable(owner_src));
  a_owner_only_body: assert property (@(posedge clk) disable iff (!rst_n)
    owner_valid && out_valid |-> out_type inside {2'd1, 2'd2});

  // REQ-NOC-005: release only on an accepted tail; tail valid alone does not release.
  a_release: assert property (@(posedge clk) disable iff (!rst_n)
    $fell(owner_valid) |-> $past(accept && out_type == 2'd2));
endmodule
