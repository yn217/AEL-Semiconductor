"""Start the workbench on an isolated, authored signal-flow fixture."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sael
import serve


def main():
    project = Path(sys.argv[1])
    (project / "rtl").mkdir(parents=True)
    (project / "specs").mkdir()
    (project / "rtl/top.sv").write_text("""module flow_leaf(
  input logic clk, sel,
  input logic [7:0] a, b,
  output logic [7:0] y
);
  always_ff @(posedge clk)
    if (sel) y <= a;
    else     y <= b;
endmodule
module top(input logic clk, sel,
  input logic [7:0] a0, b0, a1, b1,
  output logic [7:0] y0, y1);
  flow_leaf u0(.clk(clk), .sel(sel), .a(a0), .b(b0), .y(y0));
  flow_leaf u1(.clk(clk), .sel(sel), .a(a1), .b(b1), .y(y1));
endmodule
""", encoding="utf8")
    (project / "specs/top.md").write_text("# Signal flow fixture\nThe leaf selects a or b on the clock edge.\n", encoding="utf8")
    reply, code = sael.execute(sael.parse(["init", "--root", str(project), "--spec", "specs/top.md",
        "--rtl", "rtl/top.sv", "--top", "top", "--requirement", "REQ-FLOW-001:1:2"]))
    if code:
        raise RuntimeError(reply)
    serve.run(project=project, port=0)


if __name__ == "__main__":
    main()
