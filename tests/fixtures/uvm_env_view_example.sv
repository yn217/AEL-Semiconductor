package env_pkg;
  class env_txn extends uvm_sequence_item;
  endclass
  class env_monitor extends uvm_monitor;
    uvm_analysis_port #(env_txn) ap;
  endclass
  class env_agent extends uvm_agent;
    env_monitor mon;
    function void build_phase(uvm_phase phase);
      mon = env_monitor::type_id::create("mon", this);
    endfunction
    function void connect_phase(uvm_phase phase);
      mon.ap.connect(sb_imp);
    endfunction
  endclass
  class env_scoreboard extends uvm_scoreboard;
  endclass
  class env_env extends uvm_env;
    env_agent agt_a, agt_b;
    env_scoreboard sb;
    function void build_phase(uvm_phase phase);
      agt_a = env_agent::type_id::create("agt_a", this);
      agt_b = env_agent::type_id::create("agt_b", this);
      sb = env_scoreboard::type_id::create("sb", this);
    endfunction
    function void connect_phase(uvm_phase phase);
      agt_a.mon.ap.connect(sb.imp_a);
      agt_b.mon.ap.connect(sb.imp_b);
    endfunction
  endclass
endpackage
