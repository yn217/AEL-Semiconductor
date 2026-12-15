module width_leaf #(parameter int WIDTH=8) (input logic [WIDTH-1:0] a, output logic [WIDTH-1:0] y);
  assign y = a;
endmodule

module top(input logic [7:0] a8, input logic [15:0] a16, output logic [7:0] y8, output logic [15:0] y16);
  width_leaf #(.WIDTH(8)) u8 (.a(a8), .y(y8));
  width_leaf #(.WIDTH(16)) u16 (.a(a16), .y(y16));
endmodule
