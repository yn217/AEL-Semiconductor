// Input FIFO for one (input, VC) source. Pops only when the output accepts a
// flit from this source (REQ-NOC-006).
`timescale 1ns/100ps
module noc_input_fifo #(
  parameter int W = 66,       // flit type (2) + data
  parameter int DEPTH = 4,
  localparam int A_W = $clog2(DEPTH)
) (
  input  logic         clk,
  input  logic         rst_n,
  input  logic         push,
  input  logic [W-1:0] push_flit,
  input  logic         pop,
  output logic         full,
  output logic         nonempty,
  output logic [W-1:0] head
);
  logic [W-1:0] mem [DEPTH];
  logic [A_W:0] wr, rd;
  assign nonempty = wr != rd;
  assign full = (wr[A_W] != rd[A_W]) && (wr[A_W-1:0] == rd[A_W-1:0]);
  assign head = mem[rd[A_W-1:0]];
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      wr <= '0;
      rd <= '0;
    end else begin
      if (push) begin
        mem[wr[A_W-1:0]] <= push_flit;
        wr <= wr + 1'b1;
      end
      if (pop) rd <= rd + 1'b1;
    end
  end
endmodule
