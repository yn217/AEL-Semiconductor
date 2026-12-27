`timescale 1ns/100ps
module noc_credit_reset_boundary_tb;
  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;
  logic [1:0] in_valid = 0, in_ready, in_vc = 0, credit_return = 0, credit_violation;
  logic [1:0][1:0] in_type = '0;
  logic [1:0][63:0] in_data = '0;
  logic out_valid, out_ready = 0, out_vc;
  logic [1:0] out_type;
  logic [63:0] out_data;
  localparam logic [1:0] HEAD = 0, BODY = 1, TAIL = 2, SINGLE = 3;
  noc_credit dut (.*);

  task automatic push(int port_index, bit vc, logic [1:0] typ, logic [63:0] data);
    in_valid[port_index] = 1; in_vc[port_index] = vc;
    in_type[port_index] = typ; in_data[port_index] = data;
    #1;
    while (!in_ready[port_index]) begin @(negedge clk); #1; end
    @(negedge clk);
    in_valid[port_index] = 0;
  endtask
  task automatic receive(bit vc, logic [1:0] typ, logic [63:0] data);
    out_ready = 1;
    #1;
    while (!out_valid) begin @(negedge clk); #1; end
    if (out_vc != vc || out_type != typ || out_data != data || (|credit_violation))
      $fatal(1, "unexpected output after reset");
    @(negedge clk);
    out_ready = 0;
  endtask

  initial begin
    repeat (3) @(negedge clk);
    rst_n = 1;
    push(0, 0, HEAD, 64'd10);
    receive(0, HEAD, 64'd10);
    push(0, 0, BODY, 64'd11);
    push(0, 0, TAIL, 64'd12);
    push(1, 1, SINGLE, 64'd20);
    // Discard the locked packet, queued competing flit, and consumed credit.
    rst_n = 0;
    #1;
    if (out_valid || (|in_ready) || (|credit_violation)) $fatal(1, "reset gating");
    repeat (2) @(negedge clk);
    rst_n = 1;
    repeat (3) begin
      #1;
      if (out_valid) $fatal(1, "old flit survived reset");
      @(negedge clk);
    end
    for (int i = 0; i < 4; i++) begin
      push(1, 0, SINGLE, 64'(100 + i));
      receive(0, SINGLE, 64'(100 + i));
    end
    push(1, 0, SINGLE, 64'd104);
    out_ready = 1;
    repeat (4) begin
      #1;
      if (out_valid) $fatal(1, "credit not exhausted after four sends");
      @(negedge clk);
    end
    credit_return = 1;
    #1;
    if (out_valid) $fatal(1, "same-edge return used early");
    @(negedge clk);
    credit_return = 0;
    receive(0, SINGLE, 64'd104);
    $display("PASS reset packet discard and credit restoration");
    $finish;
  end
  initial begin #3000; $fatal(1, "timeout"); end
endmodule
