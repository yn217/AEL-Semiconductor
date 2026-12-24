// Output mux: presents the head flit of the current source and its VC.
`timescale 1ns/100ps
module noc_output_mux #(
  parameter int W = 66
) (
  input  logic [3:0][W-1:0] heads,
  input  logic [1:0]        src,
  output logic [W-1:0]      flit,
  output logic              vc
);
  assign flit = heads[src];
  assign vc = src[0];   // source index is {input, VC}
endmodule
