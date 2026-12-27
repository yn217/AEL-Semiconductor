// Directed counter contract test. An illegal send at zero must be flagged
// even when a credit is returned on the same edge.
`timescale 1ns/100ps
module noc_credit_counter_boundary_tb;
  logic clk = 0;
  always #5 clk = ~clk;
  logic rst_n = 0, sent = 0, returned = 0;
  logic [2:0] credit;
  logic violation;
  noc_credit_counter #(.C(4)) dut (.*);

  task automatic step(input bit s, input bit r, input int expected_credit,
                      input bit expected_violation);
    @(negedge clk);
    sent = s;
    returned = r;
    #1;
    if (violation !== expected_violation)
      $fatal(1, "violation=%b expected=%b", violation, expected_violation);
    @(posedge clk);
    #1;
    if (credit !== 3'(expected_credit))
      $fatal(1, "credit=%0d expected=%0d", credit, expected_credit);
  endtask

  initial begin
    @(negedge clk);
    rst_n = 1;
    step(1, 0, 3, 0);
    step(1, 0, 2, 0);
    step(1, 0, 1, 0);
    step(1, 0, 0, 0);
    // Recovery on an illegal edge is fixture-specific. This counter holds.
    step(1, 1, 0, 1);
    step(0, 1, 1, 0);
    step(1, 1, 1, 0);
    $display("PASS counter boundary");
    $finish;
  end
endmodule
