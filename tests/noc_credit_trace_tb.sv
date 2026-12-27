// Trace bench for noc_credit (REM-050). It holds no expected values: it drives a contract-honouring
// random environment and prints the pre-edge port values of every clock edge as one "TR" line,
// which tests/test_noc_credit_rtl_oracle.py feeds to examples/noc_credit/verif/noc_credit_oracle.py.
// With +define+NOC_SVA the SVA module is instantiated, so its assertions run in the same simulation.
// Flit type: 0 head, 1 body, 2 tail, 3 single. Source s = 2 * input + VC.
`timescale 1ns/100ps
module noc_credit_trace_tb;
  localparam int CYCLES_DRAIN = 5000, RESET_AT = 3000, BAD_RETURN_AT = 5400, END_AT = 5420;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;

  logic [1:0] in_valid = '0, in_ready, in_vc = '0, credit_return = '0, credit_violation;
  logic [1:0][1:0] in_type = '0;
  logic [1:0][63:0] in_data = '0;
  logic out_valid, out_ready = 0, out_vc;
  logic [1:0] out_type;
  logic [63:0] out_data;

  noc_credit dut (.*);

`ifdef NOC_SVA
  noc_credit_sva #(.C(4)) u_sva (
    .clk, .rst_n, .out_valid, .out_ready, .out_vc, .out_type, .out_data,
    .credit_return, .credit_violation,
    .credit(dut.credit), .owner_valid(dut.owner_valid), .owner_src(dut.owner_src));
`endif

  int cyc = 0;
  bit gen_enable = 1;
  bit bad_return;
  int bad_returns = 0;
  int enable_bad_return = 0;
  int directed_tail = 0;
  int packet_negative = 0;
  int plan_len [2][2], plan_idx [2][2];
  bit pend_valid [2];
  logic pend_vc [2];
  logic [1:0] pend_type [2];
  logic [63:0] pend_data [2];
  longint unsigned counter = 0;
  int outstanding [2];

  function automatic void clear_env();
    for (int i = 0; i < 2; i++) begin
      pend_valid[i] = 0;
      outstanding[i] = 0;
      for (int v = 0; v < 2; v++) begin plan_len[i][v] = 0; plan_idx[i][v] = 0; end
    end
  endfunction

  initial begin
    clear_env();
    void'($value$plusargs("PACKET_NEGATIVE=%d", packet_negative));
    void'($value$plusargs("BAD_RETURN=%d", enable_bad_return));
    void'($value$plusargs("DIRECTED_TAIL=%d", directed_tail));
  end

  always @(negedge clk) begin
    cyc++;
    if (directed_tail != 0) begin
      rst_n = cyc >= 3;
      in_valid = '0; in_vc = '0; in_type = '0; in_data = '0;
      credit_return = '0; out_ready = 1;
      case (cyc)
        3: begin
          in_valid[1] = 1; in_vc[1] = 1; in_type[1] = 2'd3; in_data[1] = 64'd10;
        end
        5: begin
          in_valid[0] = 1; in_type[0] = 2'd0; in_data[0] = 64'd20;
        end
        6: begin
          in_valid[0] = 1; in_type[0] = 2'd2; in_data[0] = 64'd21;
        end
        7: begin
          in_valid[1] = 1; in_vc[1] = 1; in_type[1] = 2'd3; in_data[1] = 64'd30;
          out_ready = 0; credit_return[1] = 1;
        end
        8: out_ready = 0;
        11: credit_return[0] = 1;
        12: credit_return = 2'b11;
        default: ;
      endcase
    end else if (packet_negative != 0) begin
      rst_n = !(cyc < 3 || cyc == 7 || cyc == 12);
      in_valid = '0; credit_return = '0; out_ready = 1;
      // Each malformed packet is isolated by a coordinated reset. No
      // recovery behavior is assumed for the malformed packet itself.
      if (cyc == 4 || cyc == 9 || cyc == 15) begin
        in_valid[0] = 1; in_vc[0] = 0;
        in_type[0] = cyc == 4 ? 2'd1 : cyc == 9 ? 2'd2 : 2'd3;
        in_data[0] = 64'(cyc);
      end
    end else begin
    rst_n = !(cyc < 3 || cyc == RESET_AT);
    if (cyc == CYCLES_DRAIN) gen_enable = 0;
    if (!rst_n) begin
      clear_env();
      in_valid = '0; out_ready = 0; credit_return = '0;
    end else begin
      for (int i = 0; i < 2; i++) begin
        if (!pend_valid[i] && $urandom_range(0, 9) < 7) begin
          int v, n, choice;
          v = $urandom_range(0, 1);
          // REQ-NOC-007 assumes the owner's flits arrive in finite time. An input that switched
          // to its other VC in the middle of a packet could stall behind a full FIFO of that VC
          // and never present the owner's next flit, so finish the started packet first.
          for (int w = 0; w < 2; w++)
            if (plan_idx[i][w] > 0 && plan_idx[i][w] < plan_len[i][w]) v = w;
          if (plan_idx[i][v] == plan_len[i][v] && gen_enable) begin
            choice = $urandom_range(0, 4);
            case (choice)
              0, 1: n = 1;
              2: n = 2;
              3: n = 3;
              default: n = 5;
            endcase
            plan_len[i][v] = n;
            plan_idx[i][v] = 0;
          end
          if (plan_idx[i][v] < plan_len[i][v]) begin
            pend_valid[i] = 1;
            pend_vc[i] = 1'(v);
            pend_type[i] = plan_len[i][v] == 1 ? 2'd3 : plan_idx[i][v] == 0 ? 2'd0
                         : plan_idx[i][v] == plan_len[i][v] - 1 ? 2'd2 : 2'd1;
            counter++;
            pend_data[i] = counter;
            plan_idx[i][v]++;
          end
        end
        in_valid[i] = pend_valid[i];
        in_vc[i] = pend_vc[i];
        in_type[i] = pend_type[i];
        in_data[i] = pend_data[i];
      end
      out_ready = $urandom_range(0, 9) < 6;
      for (int v = 0; v < 2; v++)
        credit_return[v] = outstanding[v] > 0 && $urandom_range(0, 9) < 4;
      // One illegal return at full credit after the traffic has drained (VP-NOC-11).
      bad_return = enable_bad_return != 0 && cyc == BAD_RETURN_AT && outstanding[0] == 0;
      if (bad_return) begin
        credit_return = 2'b01;
        bad_returns++;
      end
    end
    end
  end

  always @(negedge clk) begin
    if (cyc == (directed_tail != 0 ? 20 : packet_negative != 0 ? 25 : END_AT)) begin
      $display("DONE cycles=%0d bad_returns=%0d", cyc, bad_returns);
      $finish;
    end
  end

  // Sample 1 ns before every rising edge (edges at 5, 15, 25 ns), when the negedge stimulus and
  // the combinational outputs have settled. Reading the ports inside an @(posedge clk) block
  // races with the DUT's flip-flops on the same edge, and a post-edge out_valid miscounted the
  // outstanding credits, so the environment returned credits it did not owe.
  initial begin
    #4;
    forever begin
      sample_edge();
      #10;
    end
  end

  task automatic sample_edge();
    $display("TR %0d %0d %0d %0d %0d %0d %0d %0d %0d %h %h %0d %0d %0d %0d %h %0d %0d %0d %0d",
             rst_n, in_valid[0], in_valid[1], in_ready[0], in_ready[1], in_vc[0], in_vc[1],
             in_type[0], in_type[1], in_data[0], in_data[1], out_valid, out_ready, out_vc,
             out_type, out_data, credit_return[0], credit_return[1],
             credit_violation[0], credit_violation[1]);
    if (rst_n) begin
      for (int i = 0; i < 2; i++) if (in_valid[i] && in_ready[i]) pend_valid[i] = 0;
      for (int v = 0; v < 2; v++) if (credit_return[v] && outstanding[v] > 0) outstanding[v]--;
      if (out_valid && out_ready) outstanding[out_vc]++;
    end
  endtask
endmodule
