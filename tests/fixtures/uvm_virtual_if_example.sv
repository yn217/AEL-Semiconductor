class vif_env extends uvm_env;
  virtual my_if vif;
  virtual interface other_if oif;
  virtual function void helper();
  endfunction
  `uvm_component_utils(vif_env)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    uvm_config_db#(virtual my_if)::set(this, "*", "vif", vif);
    uvm_config_db#(int)::set(this, "*", "depth", 4);
  endfunction
endclass
