"""Copy registered runtime resources into both installed and source builds."""
from pathlib import Path
from setuptools import setup
from setuptools.command.build_py import build_py


class BuildWithRuntimeResources(build_py):
    def resource_paths(self):
        root = Path(__file__).resolve().parent
        seen = set()
        for line in (root / "MANIFEST.in").read_text(encoding="utf-8").splitlines():
            if line.startswith("recursive-include "):
                _, directory, *patterns = line.split()
                if directory not in {"viewer", "contracts", "examples"}:
                    continue
                for pattern in patterns:
                    for source in sorted((root / directory).rglob(pattern)):
                        relative = source.relative_to(root)
                        if source.is_file() and relative not in seen:
                            seen.add(relative)
                            yield source, Path(self.build_lib) / relative
            if line.startswith("include "):
                relative = Path(line.removeprefix("include "))
                if relative.parts[0] in {"viewer", "contracts", "examples"} and relative not in seen:
                    seen.add(relative)
                    yield root / relative, Path(self.build_lib) / relative

    def run(self):
        super().run()
        for source, destination in self.resource_paths():
            self.mkpath(str(destination.parent))
            self.copy_file(str(source), str(destination))

    def get_outputs(self, include_bytecode=1):
        return super().get_outputs(include_bytecode) + [
            str(destination) for _, destination in self.resource_paths()
        ]


setup(cmdclass={"build_py": BuildWithRuntimeResources})
