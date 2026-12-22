// SVA for noc_credit (REM-050), written from specs/noc_credit.md only.
// Observes ports and a per-VC credit ledger kept here; no DUT internals.
// NOT compiled or run in the authoring environment (no simulator available).
`timescale 1ns/100ps
module noc_credit_sva #(parameter int C = 4) (
  input logic clk, rst_n,
  input logic out_valid, out_ready, out_vc,
  input logic [1:0] out_type,
  input logic [63:0] out_data,
  input logic [1:0] credit_return
);
  logic [2:0] ledger [2];
  wire accept = out_valid && out_ready;
  wire head_or_single = out_type == 2'd0 || out_type == 2'd3;

  always_ff @(posedge clk) begin
    for (int v = 0; v < 2; v++) begin
      if (!rst_n) ledger[v] <= 3'(C);
      else ledger[v] <= ledger[v] - 3'(accept && out_vc == 1'(v)) + 3'(credit_return[v]);
    end
  end

  // REQ-NOC-002: a presented flit needs pre-edge credit; a same-edge return does not count.
  a_send_needs_credit: assert property (@(posedge clk) rst_n && out_valid |-> ledger[out_vc] != 0);
  // REQ-NOC-006: presented flit, VC and type are held until accepted.
  a_hold: assert property (@(posedge clk) disable iff (!rst_n)
    out_valid && !out_ready |=> out_valid && $stable(out_vc) && $stable(out_type) && $stable(out_data));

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
