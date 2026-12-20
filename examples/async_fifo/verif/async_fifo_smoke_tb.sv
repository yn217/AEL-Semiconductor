// Minimal normal-case smoke test for the async_fifo evaluation fixture (L28).
// Not the independent gold model: the expected values come from a plain
// transaction queue updated at each domain's accepting edge (spec section 4).
// Covers: two unrelated clocks (10 ns / 17 ns, edges never coincide), pointer
// wrap, sender Gray one-bit steps, flag suppression (no overflow/underflow),
// FIFO order, ready gating after reset, and a common reset with data inside.
// Also covers clock stop/restart (VP-AF-04/05). Synchronizer faults are separate.
`timescale 1ns/100ps
module async_fifo_smoke_tb;
  localparam int WIDTH = 32;
  localparam int DEPTH = 8;

  logic wclk = 0, rclk = 0, arst_n = 0;
  logic wr_en = 0, rd_en = 0;
  logic [WIDTH-1:0] wr_data = '0;
  logic full, wr_accept, w_ready, empty, rd_accept, rd_valid, r_ready;
  logic [WIDTH-1:0] rd_data;

  async_fifo #(.WIDTH(WIDTH), .DEPTH(DEPTH)) dut (.*);

  bit w_run = 1, r_run = 1;
  always #5   if (w_run) wclk = ~wclk; else wclk = 0;
  always #8.5 if (r_run) rclk = ~rclk; else rclk = 0;

  // Expected-value queue, independent of the RTL pointers.
  logic [WIDTH-1:0] queue [$];
  logic [WIDTH-1:0] pending;
  int writes = 0, reads = 0, gray_steps = 0, errors = 0;
  int write_pct = 100, read_pct = 100;
  logic r_acc_last = 0;
  int stopped_count;
  logic [$clog2(DEPTH):0] prev_wgray, prev_rgray;
  logic [WIDTH-1:0] next_value = 32'h1000_0000;

  task automatic fail(string msg);
    errors++;
    $display("FAIL t=%0t %s", $time, msg);
  endtask

  // ---- write domain: drive at negedge, sample settled handshake, commit at posedge ----
  always @(negedge wclk) begin
    wr_en <= ($urandom_range(99) < write_pct);
    wr_data <= next_value;
    #1;
    if (wr_accept !== (w_ready && wr_en && !full)) fail("wr_accept differs from local condition");
    if (!w_ready && wr_accept) fail("write accepted before w_ready");
  end
  always @(posedge wclk) begin
    if (wr_accept) begin
      queue.push_back(wr_data);
      writes++;
      next_value++;
      if (queue.size() > DEPTH) fail($sformatf("overflow: %0d entries", queue.size()));
    end
  end
  // REQ-AF-002: sender Gray changes by at most one bit per update.
  // Each pointer is sampled in its own domain; the jump to zero on reset
  // assert is a reset, not a pointer update, so it is not counted.
  always @(negedge wclk) begin
    if (!w_ready) prev_wgray = '0;
    else begin
      if ($countones(dut.wgray ^ prev_wgray) > 1) fail("write Gray changed by more than one bit");
      if (dut.wgray != prev_wgray) gray_steps++;
      prev_wgray = dut.wgray;
    end
  end
  always @(negedge rclk) begin
    if (!r_ready) prev_rgray = '0;
    else begin
      if ($countones(dut.rgray ^ prev_rgray) > 1) fail("read Gray changed by more than one bit");
      prev_rgray = dut.rgray;
    end
  end

  // ---- read domain ----
  always @(negedge rclk) begin
    // Check the response registered at the previous posedge.
    if (rd_valid !== r_acc_last) fail("rd_valid does not follow the accepted read");
    if (r_acc_last && rd_data !== pending)
      fail($sformatf("order: got %h expected %h", rd_data, pending));
    rd_en <= ($urandom_range(99) < read_pct);
    #1;
    if (rd_accept !== (r_ready && rd_en && !empty)) fail("rd_accept differs from local condition");
    if (!r_ready && rd_accept) fail("read accepted before r_ready");
  end
  always @(posedge rclk) begin
    r_acc_last = rd_accept;
    if (rd_accept) begin
      if (queue.size() == 0) fail("underflow: read accepted with no data");
      else begin
        pending = queue.pop_front();
        reads++;
      end
    end
  end

  task automatic wait_ready();
    wait (w_ready && r_ready);
    repeat (2) @(posedge wclk);
  endtask

  initial begin
    prev_wgray = '0;
    prev_rgray = '0;
    // Requests are present during reset and before ready (REQ-AF-006).
    write_pct = 100; read_pct = 100;
    #23 arst_n = 1;
    wait_ready();

    // VP-AF-01: write fast, read slow -> full suppresses writes.
    write_pct = 100; read_pct = 20;
    repeat (200) @(posedge wclk);
    if (writes < 2 * DEPTH + 2) fail("pointer did not wrap during the write-heavy phase");

    // VP-AF-02: read fast, write slow -> empty suppresses reads.
    write_pct = 15; read_pct = 100;
    repeat (200) @(posedge rclk);

    // VP-AF-03: both active, both pointers wrap several times.
    write_pct = 60; read_pct = 60;
    repeat (400) @(posedge wclk);

    // VP-AF-04: stop read clock low, fill, then resume and observe progress.
    write_pct = 100; read_pct = 100;
    @(negedge rclk); r_run = 0; stopped_count = reads;
    repeat (40) @(posedge wclk);
    if (!full || queue.size() != DEPTH) fail("read stop did not safely fill FIFO");
    if (reads != stopped_count) fail("read occurred while read clock stopped");
    #2 r_run = 1;
    repeat (60) @(posedge rclk);
    if (reads <= stopped_count) fail("read clock restart made no progress");

    // VP-AF-05: stop write clock low, drain, then resume writes.
    @(negedge wclk); w_run = 0; stopped_count = writes;
    repeat (40) @(posedge rclk);
    if (!empty || queue.size() != 0) fail("write stop did not safely drain FIFO");
    if (writes != stopped_count) fail("write occurred while write clock stopped");
    #2 w_run = 1;
    repeat (40) @(posedge wclk);
    if (writes <= stopped_count) fail("write clock restart made no progress");

    // VP-AF-06 (minimal): fill, then assert the common reset with data inside.
    write_pct = 100; read_pct = 0;
    repeat (40) @(posedge wclk);
    if (!full) fail("FIFO did not reach full with reads stopped");
    @(negedge wclk);
    #2 arst_n = 0;
    #1;
    if (w_ready || r_ready) fail("ready did not drop on reset assert");
    if (full || !empty) fail("flags not cleared on reset assert");
    queue.delete();               // the reset discards logical data
    r_acc_last = 0;
    #40 arst_n = 1;
    wait_ready();
    if (full || !empty) fail("flags not reset after release");
    // New data only: nothing written before the reset may come back.
    write_pct = 50; read_pct = 50;
    repeat (300) @(posedge rclk);
    write_pct = 0; read_pct = 100;
    repeat (60) @(posedge rclk);
    if (queue.size() != 0) fail($sformatf("%0d entries left after draining", queue.size()));

    $display("SUMMARY writes=%0d reads=%0d write_gray_steps=%0d errors=%0d", writes, reads, gray_steps, errors);
    if (errors != 0) $fatal(1, "async_fifo smoke test failed");
    $display("PASS");
    $finish;
  end
endmodule
