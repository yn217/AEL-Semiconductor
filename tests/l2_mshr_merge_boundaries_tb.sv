`timescale 1ns/100ps
module l2_mshr_merge_boundaries_tb;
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
  logic [1:0] first_entry;
  logic [3:0] seen;
  l2_mshr dut (.*);

  task automatic reset_table();
    rst_n = 0; req_valid = 0; mem_ready = 0; refill_valid = 0; resp_ready = 0;
    repeat (2) @(negedge clk);
    rst_n = 1;
  endtask
  task automatic request_line(int line_index, int id, bit expected);
    req_valid = 1; req_addr = 32'h1000 + 32'(64 * line_index); req_id = 4'(id);
    #1;
    if (req_ready != expected) $fatal(1, "request boundary line=%0d id=%0d", line_index, id);
    @(negedge clk);
    req_valid = 0;
  endtask

  initial begin
    @(negedge clk);
    reset_table();
    for (int i = 0; i < 4; i++) request_line(i, i, 1);
    request_line(0, 4, 1);  // full table, waiter slot available
    seen = 0; mem_ready = 1;
    while (seen != 4'b1111) begin
      #1;
      if (mem_valid) begin
        int index;
        index = int'(mem_line) - ('h1000 >> 6);
        if (index < 0 || index > 3 || seen[index]) $fatal(1, "duplicate command");
        seen[index] = 1;
        if (index == 0) first_entry = mem_entry;
      end
      @(negedge clk);
    end
    repeat (4) begin
      #1;
      if (mem_valid) $fatal(1, "extra command after merge");
      @(negedge clk);
    end
    $display("CHECK VP-MSHR-02 CP-01 PASS");
    reset_table();
    request_line(0, 0, 1);
    request_line(0, 1, 1);
    request_line(0, 2, 0);  // waiter full, other entries free
    $display("CHECK VP-MSHR-03 CP-01 PASS");
    mem_ready = 1;
    while (!mem_valid) @(negedge clk);
    first_entry = mem_entry;
    @(negedge clk);
    mem_ready = 0; refill_entry = first_entry; refill_data = 512'h1234; refill_valid = 1;
    #1;
    if (!refill_ready || refill_violation) $fatal(1, "refill rejected");
    @(negedge clk);
    refill_valid = 0;
    request_line(0, 2, 0);  // responding line cannot merge
    resp_ready = 1;
    while (!resp_valid) @(negedge clk);
    #1;
    if (resp_id != 0 || resp_data != 512'h1234) $fatal(1, "first waiter");
    @(negedge clk);
    #1;
    if (!resp_valid || resp_id != 1 || resp_data != 512'h1234) $fatal(1, "second waiter");
    @(negedge clk);
    request_line(0, 2, 1);  // FREE after final response
    $display("CHECK VP-MSHR-09 CP-01 PASS");
    $display("PASS directed merge boundaries");
    $finish;
  end
  initial begin
    #2000;
    $fatal(1, "timeout");
  end
endmodule
