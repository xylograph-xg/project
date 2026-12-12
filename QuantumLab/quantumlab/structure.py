import numpy as np
from ase import Atoms
from ase.data import atomic_numbers
from rdkit import Chem
from rdkit.Chem import AllChem


def load(path, charge, multiplicity):
    if path.suffix.lower() == ".sdf":
        supplier = Chem.SDMolSupplier(str(path), removeHs=False)
        for m in supplier:
            if m is None or not m.GetNumConformers() or not m.GetConformer().Is3D():
                raise ValueError("SDF requires valid explicit 3D coordinates")
            if any(a.GetNumImplicitHs() or a.GetNumExplicitHs() for a in m.GetAtoms()):
                raise ValueError("SDF requires individual hydrogen atom coordinates")
            if Chem.GetFormalCharge(m) != charge:
                raise ValueError("SDF formal charge conflicts with configuration")
            yield geometry(
                [a.GetSymbol() for a in m.GetAtoms()],
                m.GetConformer().GetPositions(),
                charge,
                multiplicity,
            )
    elif path.suffix.lower() == ".xyz":
        lines = iter(path.read_text().splitlines())
        for header in lines:
            if not header.strip():
                continue
            n = int(header)
            if n < 1 or next(lines, None) is None:
                raise ValueError("invalid XYZ header")
            rows = [next(lines, "").split() for _ in range(n)]
            if any(len(row) != 4 for row in rows):
                raise ValueError("XYZ requires element and three Cartesian coordinates")
            yield geometry(
                [r[0] for r in rows], [r[1:] for r in rows], charge, multiplicity
            )
    else:
        raise ValueError("expected SDF or XYZ")


def geometry(symbols, xyz, charge, mult):
    coords = np.array(xyz, dtype=float)
    if (
        not symbols
        or coords.shape != (len(symbols), 3)
        or not np.isfinite(coords).all()
    ):
        raise ValueError("invalid geometry")
    if type(charge) != int or type(mult) != int:
        raise ValueError("charge and multiplicity must be integers")
    if any(s not in atomic_numbers or atomic_numbers[s] == 0 for s in symbols):
        raise ValueError("unknown or dummy element")
    n = sum(atomic_numbers[s] for s in symbols) - charge
    if n < 1 or mult < 1 or mult > n + 1 or (n - mult + 1) % 2:
        raise ValueError("electron count and multiplicity incompatible")
    atoms = Atoms(symbols, positions=coords)
    distances = atoms.get_all_distances()
    np.fill_diagonal(distances, np.inf)
    if distances.min() < 0.2:
        raise ValueError("overlapping nuclei")
    return {
        "symbols": symbols,
        "angstrom": coords.tolist(),
        "charge": charge,
        "multiplicity": mult,
    }


def embed(smiles, count, seed, outfile):
    if count < 1 or outfile.exists():
        raise ValueError("use positive count and a fresh SDF path")
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    params = AllChem.ETKDGv3()
    params.randomSeed = seed
    ids = AllChem.EmbedMultipleConfs(mol, numConfs=count, params=params)
    if not ids:
        raise ValueError("embedding failed")
    with Chem.SDWriter(str(outfile)) as writer:
        mol.SetProp("generator", f"RDKit ETKDGv3 seed={seed}, SMILES={smiles}")
        for i in ids:
            writer.write(mol, confId=i)
