`timescale 1ns/100ps
// VP-MSHR-01/02/03/04: byte offsets, adjacent lines and repeated banks.
// Check only the public interface; the allocation entry numbers are not assumed.
module l2_mshr_line_boundaries_tb;
  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;
  logic req_valid = 0, req_ready, mem_valid, mem_ready = 0, mem_bank;
  logic [3:0] req_id = 0, resp_id;
  logic [31:0] req_addr = 0;
  logic [1:0] mem_entry, refill_entry = 0;
  logic [25:0] mem_line;
  logic refill_valid = 0, refill_ready, refill_violation;
  logic [511:0] refill_data = '0, resp_data;
  logic resp_valid, resp_ready = 0;
  logic [3:0] seen;
  logic [1:0] first_entry;
  l2_mshr dut (.*);

  task automatic request_at(logic [31:0] addr, logic [3:0] id, bit ready_expected);
    req_valid = 1;
    req_addr = addr;
    req_id = id;
    #1;
    if (req_ready != ready_expected) $fatal(1, "request boundary addr=%h", addr);
    @(negedge clk);
    req_valid = 0;
  endtask

  initial begin
    repeat (2) @(negedge clk);
    rst_n = 1;
    request_at(32'h103f, 0, 1);  // last byte of line 0
    request_at(32'h1000, 1, 1);  // same line, first byte
    request_at(32'h1040, 2, 1);  // adjacent line, other bank
    request_at(32'h1080, 3, 1);  // different line, same bank as line 0
    request_at(32'h10ff, 4, 1);
    request_at(32'h1100, 5, 0);  // no free entry
    request_at(32'h1008, 6, 0);  // same line, waiter full

    seen = 0;
    mem_ready = 1;
    while (seen != 4'b1111) begin
      #1;
      if (mem_valid) begin
        int line_index;
        line_index = int'(mem_line) - ('h1000 >> 6);
        if (line_index < 0 || line_index > 3) $fatal(1, "unexpected line");
        if (seen[line_index] || mem_bank != 1'(line_index))
          $fatal(1, "duplicate command or incorrect bank");
        seen[line_index] = 1;
        if (line_index == 0) first_entry = mem_entry;
      end
      @(negedge clk);
    end
    mem_ready = 0;
    refill_entry = first_entry;
    refill_data = 512'h1234;
    refill_valid = 1;
    #1;
    if (!refill_ready || refill_violation) $fatal(1, "refill rejected");
    @(negedge clk);
    refill_valid = 0;
    while (!resp_valid) @(negedge clk);
    #1;
    if (resp_id != 0 || resp_data != 512'h1234) $fatal(1, "first waiter");
    resp_ready = 1;
    @(negedge clk);
    #1;
    if (!resp_valid || resp_id != 1 || resp_data != 512'h1234) $fatal(1, "second waiter");
    @(negedge clk);
    $display("PASS line offset and bank boundaries");
    $finish;
  end

  initial begin
    #2000;
    $fatal(1, "timeout");
  end
endmodule
