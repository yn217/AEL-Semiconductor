// Provisional evaluation RTL for docs/42 (not a product run).
module sram #(parameter WIDTH = 8, parameter DEPTH = 8) (
  input  logic                     clk,
  input  logic                     we,
  input  logic [2:0]               waddr,
  input  logic [WIDTH-1:0]         wdata,
  input  logic [2:0]               raddr,
  output logic [WIDTH-1:0]         rdata,
  output logic                     addr_error
);
  logic [WIDTH-1:0] mem [0:DEPTH-1];
  always_ff @(posedge clk) begin
    rdata <= mem[raddr];
    if (we) mem[waddr] <= wdata;
  end
  assign addr_error = 1'b0;
endmodule
