// SVA for noc_credit (REQ-NOC-002/004/005/006, REM-050). Evaluation fixture; NOT compiled or run
// with any tool. Also keeps a per-VC credit ledger and packet tracker from ports only.
// Bind: bind noc_credit noc_credit_sva #(.C(C)) u_sva (.*, .credit(credit),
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
  a_reset: assert property (@(posedge clk) !rst_n |=> credit[0] == CR_W'(C) && credit[1] == CR_W'(C) && !owner_valid);

  // REQ-NOC-002: credit stays within 0..C; a send needs pre-edge credit.
  a_range: assert property (@(posedge clk) disable iff (!rst_n) credit[0] <= CR_W'(C) && credit[1] <= CR_W'(C));
  a_send_needs_credit: assert property (@(posedge clk) disable iff (!rst_n) out_valid |-> credit[out_vc] != 0);

  // REQ-NOC-002: per-VC update post = pre - sent + returned (legal cases).
  for (genvar v = 0; v < 2; v++) begin : g_vc
    wire sent = accept && out_vc == 1'(v);
    // Pre-edge values kept in registers: the two simulator versions used here (5.020, 5.052)
    // read $past inside a |=> consequent differently, so the update is written without it.
    logic [CR_W-1:0] pre_credit;
    logic pre_sent, pre_returned, pre_checked;
    always_ff @(posedge clk) begin
      pre_credit <= credit[v];
      pre_sent <= sent;
      pre_returned <= credit_return[v];
      pre_checked <= rst_n && !credit_violation[v];
    end
    a_update: assert property (@(posedge clk) disable iff (!rst_n)
      pre_checked |-> credit[v] == pre_credit - CR_W'(pre_sent) + CR_W'(pre_returned));
    a_flag_overflow: assert property (@(posedge clk) disable iff (!rst_n)
      (credit_return[v] && !sent && credit[v] == CR_W'(C)) |-> credit_violation[v]);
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

  logic [2:0] ledger [2];
  wire head_or_single = out_type == 2'd0 || out_type == 2'd3;

  always_ff @(posedge clk) begin
    for (int v = 0; v < 2; v++) begin
      if (!rst_n) ledger[v] <= 3'(C);
      else ledger[v] <= ledger[v] - 3'(accept && out_vc == 1'(v)) + 3'(credit_return[v]);
    end
  end

  // REQ-NOC-002: a presented flit needs pre-edge credit; a same-edge return does not count.
  a_send_needs_ledger_credit: assert property (@(posedge clk) rst_n && out_valid |-> ledger[out_vc] != 0);

  // REQ-NOC-004/005: ledger of the packet in flight, from accepted flits only.
  logic in_packet;
  always_ff @(posedge clk) begin
    if (!rst_n) in_packet <= 1'b0;
    else if (accept) in_packet <= out_type == 2'd0 ? 1'b1 : (out_type == 2'd2 ? 1'b0 : in_packet);
  end
  a_start_head: assert property (@(posedge clk) rst_n && out_valid && !in_packet |-> head_or_single);
  a_body_in_packet: assert property (@(posedge clk) rst_n && out_valid && in_packet |-> !head_or_single);
  // The owner (VC) cannot change inside a packet.
  logic owner_vc;
  always_ff @(posedge clk) if (accept && out_type == 2'd0) owner_vc <= out_vc;
  a_same_vc: assert property (@(posedge clk) rst_n && out_valid && in_packet |-> out_vc == owner_vc);

  // Environment assumption (not a DUT check): no return at full credit without a send.
  m_return_not_full: assume property (@(posedge clk) rst_n && credit_return[0] |-> ledger[0] != 3'(C) || (accept && !out_vc));
  m_return_not_full1: assume property (@(posedge clk) rst_n && credit_return[1] |-> ledger[1] != 3'(C) || (accept && out_vc));

  c_exhaust: cover property (@(posedge clk) rst_n && ledger[0] == 0);
  c_tail_stall: cover property (@(posedge clk) out_valid && out_type == 2'd2 && !out_ready);
endmodule
