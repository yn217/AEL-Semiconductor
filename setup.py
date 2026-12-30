"""Setuptools entry point. Runtime resource handling lives in sael.build_resources."""
from pathlib import Path
import sys

from setuptools import setup

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from sael.build_resources import BuildWithRuntimeResources

setup(cmdclass={"build_py": BuildWithRuntimeResources})
