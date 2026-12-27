// Trace bench for the L2 MSHR evaluation RTL (REM-049, #211). It holds no expected values: it drives a
// contract-honouring random environment and prints the port values of every clock edge as one "TR"
// line, sampled 1 ns before the edge. tests/test_l2_mshr_rtl_oracle.py turns the lines into events
// for tests/reference/l2_mshr_oracle.py, which reads no RTL.
// With +define+L2_SVA the SVA module examples/l2_mshr/verif/l2_mshr_sva.sv runs in the same simulation.
//
//   TR <rst_n> <req_valid> <req_ready> <req_id> <req_addr> <mem_valid> <mem_ready> <mem_entry>
//      <mem_line> <refill_valid> <refill_ready> <refill_entry> <refill_tag> <refill_violation>
//      <resp_valid> <resp_ready> <resp_id> <resp_tag> <mem_bank>
// The memory model writes the line of the command into the low 32 bits of the refill data (tag), so a
// response names its line from the ports alone. Scenario: +SCN=mix|full|merge|cmdstall|respstall|
// reset|violation, +SEED=<n>.
`timescale 1ns/100ps
module l2_mshr_trace_tb;
  localparam int N = 4, ID_W = 4, ADDR_W = 32, DATA_W = 512, E_W = 2, LINE_W = 26;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;                 // rising edges at 5, 15, 25 ns

  logic req_valid = 0, req_ready, mem_valid, mem_ready = 0, mem_bank;
  logic refill_valid = 0, refill_ready, refill_violation, resp_valid, resp_ready = 0;
  logic [ID_W-1:0] req_id = '0, resp_id;
  logic [ADDR_W-1:0] req_addr = '0;
  logic [E_W-1:0] mem_entry, refill_entry = '0;
  logic [LINE_W-1:0] mem_line;
  logic [DATA_W-1:0] refill_data = '0, resp_data;

  l2_mshr #(.N(N), .ID_W(ID_W), .ADDR_W(ADDR_W), .DATA_W(DATA_W)) dut (.*);

`ifdef L2_SVA
  l2_mshr_sva #(.ID_W(ID_W), .DATA_W(DATA_W), .E_W(E_W), .LINE_W(LINE_W)) u_sva (
    .clk, .rst_n, .mem_valid, .mem_ready, .mem_entry, .mem_line,
    .resp_valid, .resp_ready, .resp_id, .resp_data);
`endif

  string scn = "mix";
  int seed = 1;
  int req_pct = 60, mem_ready_pct = 70, refill_pct = 50, resp_ready_pct = 70, pool = 6;
  bit inject_unknown = 0, generate_on = 1, req_taken = 0;
  int cycle = 0;

  // Environment state, updated at the sample point from the handshakes seen there.
  bit id_busy [16];
  int outstanding [$];                  // entries with an accepted command and no refill yet
  logic [LINE_W-1:0] cmd_line [N];

  function automatic logic [ADDR_W-1:0] pick_addr();
    // Lines 0x100.. of a small set; even and odd lines fall in the two banks.
    int k = $urandom_range(0, pool - 1);
    return {LINE_W'(32'h100 + k), 6'($urandom_range(0, 63))};
  endfunction

  function automatic void clear_models();
    for (int i = 0; i < 16; i++) id_busy[i] = 0;
    outstanding.delete();
    req_valid = 0; refill_valid = 0; resp_ready = 0; mem_ready = 0; req_taken = 0;
  endfunction

  // Sample 1 ns before each rising edge. Reading the ports inside @(posedge clk) would race with the
  // DUT's flip-flops on the same edge.
  initial begin
    #4;
    forever begin
      sample_edge();
      #10;
    end
  end

  task automatic sample_edge();
    $display("TR %0d %0d %0d %0d %h %0d %0d %0d %h %0d %0d %0d %h %0d %0d %0d %0d %h %0d",
             rst_n, req_valid, req_ready, req_id, req_addr, mem_valid, mem_ready, mem_entry,
             mem_line, refill_valid, refill_ready, refill_entry, refill_data[31:0], refill_violation,
             resp_valid, resp_ready, resp_id, resp_data[31:0], mem_bank);
    if (rst_n) begin
      req_taken = req_valid && req_ready;                  // dropped at the next falling edge
      if (resp_valid && resp_ready) id_busy[resp_id] = 0;
      if (mem_valid && mem_ready) begin
        outstanding.push_back(int'(mem_entry));
        cmd_line[mem_entry] = mem_line;
      end
    end
  endtask

  // Drive the next cycle's inputs at the falling edge.
  always @(negedge clk) if (rst_n) begin
    cycle++;
    if (req_taken) req_valid = 0;
    req_taken = 0;
    if (!req_valid && generate_on && $urandom_range(99) < req_pct) begin
      automatic int id = -1;
      for (int k = 0; k < 16; k++) begin
        automatic int c = (k + int'($urandom_range(0, 15))) % 16;
        if (id < 0 && !id_busy[c]) id = c;
      end
      if (id >= 0) begin                // in-flight IDs stay unique (environment contract)
        id_busy[id] = 1;
        req_valid = 1;
        req_id = ID_W'(id);
        req_addr = pick_addr();
      end
    end
    mem_ready = ($urandom_range(99) < mem_ready_pct);
    refill_valid = 0;
    if (inject_unknown && cycle > 200 && outstanding.size() < N) begin
      // VP-MSHR-04: one refill for an entry with no accepted command (environment violation).
      for (int e = 0; e < N; e++)
        if (!refill_valid && !(e inside {outstanding})) begin
          refill_valid = 1;
          refill_entry = E_W'(e);
          refill_data = {{(DATA_W - 32){1'b1}}, 32'hDEAD_0000 | 32'(e)};
        end
      inject_unknown = 0;
    end else if (outstanding.size() > 0 && $urandom_range(99) < refill_pct) begin
      automatic int k = $urandom_range(0, outstanding.size() - 1);
      automatic int e = outstanding[k];
      outstanding.delete(k);
      refill_valid = 1;
      refill_entry = E_W'(e);
      refill_data = {{(DATA_W - 32) / 32{$urandom}}, 32'(cmd_line[e])};
    end
    resp_ready = ($urandom_range(99) < resp_ready_pct);
  end

  task automatic pulse_reset(int hold);
    @(negedge clk);
    rst_n = 0;
    clear_models();
    repeat (hold) @(negedge clk);
    rst_n = 1;
  endtask

  initial begin
    void'($value$plusargs("SCN=%s", scn));
    void'($value$plusargs("SEED=%d", seed));
    void'($urandom(seed));
    clear_models();
    repeat (3) @(negedge clk);
    rst_n = 1;
    case (scn)
      "mix":       begin end
      "full":      begin req_pct = 90; pool = 12; refill_pct = 15; end           // VP-MSHR-01/04/08
      "merge":     begin req_pct = 90; pool = 3; refill_pct = 20; end            // VP-MSHR-02/03/06/09
      "cmdstall":  begin req_pct = 80; mem_ready_pct = 10; end                    // VP-MSHR-05
      "respstall": begin req_pct = 80; resp_ready_pct = 10; refill_pct = 70; end  // VP-MSHR-07
      "reset":     begin req_pct = 80; pool = 5; end                              // VP-MSHR-10
      "violation": begin inject_unknown = 1; end                                  // unknown refill
      default: $fatal(1, "unknown scenario");
    endcase
    if (scn == "reset")
      for (int k = 0; k < 12; k++) begin
        repeat ($urandom_range(5, 40)) @(negedge clk);
        pulse_reset($urandom_range(1, 3));
      end
    repeat (600) @(negedge clk);
    // Drain: no new requests; commands, refills and responses all go through.
    generate_on = 0; mem_ready_pct = 100; refill_pct = 100; resp_ready_pct = 100;
    repeat (80) @(negedge clk);
    $display("END");
    $finish;
  end
endmodule
