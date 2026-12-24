// Evaluation fixture for M5, not product RTL. See specs/noc_credit.md.
// 2 inputs x 2 VCs, 1 output, 64-bit flits, C=4 credits per output VC.
// Split into input_fifo, vc_arbiter, packet_owner, credit_counter and
// output_mux so that credit and packet lock span several modules.
`timescale 1ns/100ps
module noc_credit #(
  parameter int C = 4,
  parameter int FIFO_DEPTH = 4,
  localparam int D_W = 64,
  localparam int W = D_W + 2,
  localparam int CR_W = $clog2(C + 1)
) (
  input  logic                 clk,
  input  logic                 rst_n,   // synchronous, active low, both sides together
  // inputs; flit type 0 head, 1 body, 2 tail, 3 single
  input  logic [1:0]           in_valid,
  output logic [1:0]           in_ready,
  input  logic [1:0]           in_vc,
  input  logic [1:0][1:0]      in_type,
  input  logic [1:0][D_W-1:0]  in_data,
  // output
  output logic                 out_valid,
  input  logic                 out_ready,
  output logic                 out_vc,
  output logic [1:0]           out_type,
  output logic [D_W-1:0]       out_data,
  // credit returns from the downstream VC buffers
  input  logic [1:0]           credit_return,
  output logic [1:0]           credit_violation
);
  // Source s = {input, VC}.
  logic [3:0] full, nonempty, pop;
  logic [3:0][W-1:0] heads;
  logic [1:0][CR_W-1:0] credit;
  logic owner_valid, packet_done, arb_valid;
  logic [1:0] owner_src, arb_src, cur_src;
  logic [W-1:0] cur_flit;

  for (genvar s = 0; s < 4; s++) begin : g_src
    localparam int I = s / 2;
    localparam int V = s % 2;
    noc_input_fifo #(.W(W), .DEPTH(FIFO_DEPTH)) u_input_fifo (
      .clk, .rst_n,
      .push(in_valid[I] && in_ready[I] && in_vc[I] == 1'(V)),
      .push_flit({in_type[I], in_data[I]}),
      .pop(pop[s]), .full(full[s]), .nonempty(nonempty[s]), .head(heads[s]));
  end
  for (genvar i = 0; i < 2; i++) begin : g_in_ready
    assign in_ready[i] = rst_n && !full[{1'(i), in_vc[i]}];
  end

  // REQ-NOC-003: only head/single at the FIFO head with pre-edge credit.
  logic [3:0] eligible;
  for (genvar s = 0; s < 4; s++) begin : g_eligible
    wire [1:0] head_type = heads[s][W-1:W-2];
    assign eligible[s] = nonempty[s] && (head_type == 2'd0 || head_type == 2'd3)
                         && credit[s % 2] != '0;
  end

  noc_vc_arbiter u_vc_arbiter (
    .clk, .rst_n, .owner_valid, .eligible, .out_valid, .out_ready,
    .packet_done, .done_src(cur_src), .arb_valid, .arb_src);

  // REQ-NOC-004: the owner's flits only, while an owner exists.
  assign cur_src = owner_valid ? owner_src : arb_src;
  noc_output_mux #(.W(W)) u_output_mux (.heads, .src(cur_src), .flit(cur_flit), .vc(out_vc));
  assign out_type = cur_flit[W-1:W-2];
  assign out_data = cur_flit[D_W-1:0];
  assign out_valid = rst_n && (owner_valid ? nonempty[owner_src] && credit[owner_src[0]] != '0
                                           : arb_valid);
  wire accept = out_valid && out_ready;
  // REQ-NOC-006: pop and credit decrement come from the same acceptance.
  for (genvar s = 0; s < 4; s++) begin : g_pop
    assign pop[s] = accept && cur_src == 2'(s);
  end

  noc_packet_owner u_packet_owner (
    .clk, .rst_n, .accept, .accept_type(out_type), .accept_src(cur_src),
    .owner_valid, .owner_src, .packet_done);

  for (genvar v = 0; v < 2; v++) begin : g_credit
    noc_credit_counter #(.C(C)) u_credit_counter (
      .clk, .rst_n, .sent(accept && out_vc == 1'(v)), .returned(credit_return[v]),
      .credit(credit[v]), .violation(credit_violation[v]));
  end
endmodule
