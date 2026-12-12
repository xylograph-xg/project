"""Identity of the algebra code and the numerical environment actually used."""
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path


def identity():
    here = Path(__file__).resolve().parent
    return dict(source=sha256((here/"explore.py").read_bytes()).hexdigest(),
                sympy=version("sympy"), pint=version("pint"))


if __name__ == "__main__":
    print(json.dumps(identity()))
