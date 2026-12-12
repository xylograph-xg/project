import uuid
from collections import Counter

from rdkit import Chem, rdBase
from rdkit.Chem import Descriptors, rdMolDescriptors

from .store import encode


def parse_smiles(value):
    params = Chem.SmilesParserParams()
    params.sanitize = False
    params.parseName = False
    params.allowCXSMILES = False
    params.removeHs = False
    mol = Chem.MolFromSmiles(value, params)
    if not mol or not mol.GetNumAtoms():
        raise ValueError("SMILES 无法完整解析")
    return mol


def describe(mol):
    # Explicit atom maps are input annotations; retain in the source and avoid
    # canonical deduplication of mapped molecules without reviewing the mapping.
    if (
        mol.GetStereoGroups()
        or Chem.GetMolSubstanceGroups(mol)
        or any(
            a.HasQuery()
            or a.GetAtomMapNum()
            or a.GetAtomicNum() not in (1, 5, 6, 7, 8, 9, 14, 15, 16, 17, 35, 53)
            for a in mol.GetAtoms()
        )
        or any(
            b.HasQuery()
            or str(b.GetBondType()) not in ("SINGLE", "DOUBLE", "TRIPLE", "AROMATIC")
            for b in mol.GetBonds()
        )
    ):
        raise ValueError("特殊元素、配位键、查询、映射或组立体化学需要人工审核")
    before = [
        (a.GetAtomicNum(), a.GetIsotope(), a.GetFormalCharge()) for a in mol.GetAtoms()
    ]
    bonds = [(b.GetBeginAtomIdx(), b.GetEndAtomIdx()) for b in mol.GetBonds()]
    Chem.SanitizeMol(mol)
    if before != [
        (a.GetAtomicNum(), a.GetIsotope(), a.GetFormalCharge()) for a in mol.GetAtoms()
    ] or bonds != [(b.GetBeginAtomIdx(), b.GetEndAtomIdx()) for b in mol.GetBonds()]:
        raise ValueError("RDKit 清理改变局域电荷、元素或连接关系，保留原始输入待审核")
    Chem.AssignStereochemistry(mol, cleanIt=True, force=True)
    mol = Chem.RemoveHs(mol)
    smi = Chem.MolToSmiles(mol)
    check = parse_smiles(smi)
    Chem.SanitizeMol(check)
    Chem.AssignStereochemistry(check, cleanIt=True, force=True)
    if Chem.MolToSmiles(check) != smi:
        raise ValueError("规范结构往返检查失败")
    atoms = list(Chem.AddHs(mol).GetAtoms())
    isotopes = Counter(
        f"{a.GetIsotope()}{a.GetSymbol()}" for a in atoms if a.GetIsotope()
    )
    stereo = [
        dict(
            type=str(s.type),
            atom_or_bond=s.centeredOn,
            status=str(s.specified),
            descriptor=str(s.descriptor),
        )
        for s in Chem.FindPotentialStereo(check)
    ]
    inchi = Chem.MolToInchi(mol)
    if not inchi:
        raise ValueError("无法表示为 InChI")
    return dict(
        graph_key=smi,
        canonical_smiles=Chem.MolToSmiles(mol, isomericSmiles=False),
        isomeric_smiles=smi,
        inchi=inchi,
        inchikey=Chem.InchiToInchiKey(inchi),
        formula=rdMolDescriptors.CalcMolFormula(mol),
        molecular_weight=Descriptors.MolWt(mol),
        formal_charge=Chem.GetFormalCharge(mol),
        elements=encode(Counter(a.GetSymbol() for a in atoms)),
        isotopes=encode(isotopes),
        stereo=encode(stereo),
        radicals=sum(a.GetNumRadicalElectrons() for a in atoms),
    )


def register(reg, src, digest, index, row, fmt, mol=None, problem=None, verified=False):
    db = reg.db
    previous = db.execute(
        "SELECT molecule_id,status FROM imports WHERE source=? AND record=?",
        (src, index),
    ).fetchone()
    if previous:
        return dict(previous)
    if any(
        row.get(k) is not None and not isinstance(row[k], str)
        for k in ("name", "smiles", "role", "basis")
    ) or not isinstance(row.get("aliases") or [], (list, str)):
        row, problem = {}, "结构记录的名称、SMILES、用途或别名类型无效"
    details = {}
    name = str(row.get("name") or "").strip()
    try:
        if problem:
            raise ValueError(problem)
        if mol is None:
            if not row.get("smiles"):
                raise ValueError("缺少可核验的键连结构")
            mol = parse_smiles(row["smiles"])
        details = describe(mol)
        for field in ("inchikey", "inchi", "formula", "formal_charge"):
            expected = row.get(field)
            if expected not in ("", None) and str(details[field]) != str(expected):
                raise ValueError(f"{field} 与来源不符")
    except (ValueError, RuntimeError) as err:
        details = {}
        problem = str(err)
    name = name or details.get("isomeric_smiles") or f"record {index}"
    prior = db.execute(
        "SELECT molecule_id FROM molecules WHERE graph_key=?",
        (details.get("graph_key"),),
    ).fetchone()
    mid = prior[0] if prior else "mol-" + uuid.uuid4().hex
    status = "CHECKED" if verified and details else "PENDING"
    if prior:
        db.execute(
            """UPDATE molecules SET version=version+1, status=CASE WHEN ?='CHECKED' THEN ? ELSE status END,
                   confidence=CASE WHEN ?='CHECKED' THEN 'reference-matched' ELSE confidence END WHERE molecule_id=?""",
            (status, status, status, mid),
        )
    else:
        values = dict(
            molecule_id=mid,
            name=name,
            status=status,
            source=src,
            confidence="reference-matched" if status == "CHECKED" else "unreviewed",
            **details,
        )
        db.execute(
            f"INSERT INTO molecules({','.join(values)}) VALUES({','.join('?' for _ in values)})",
            tuple(values.values()),
        )
    if row.get("external_id"):
        locator = db.execute(
            "SELECT locator FROM sources WHERE id=?", (src,)
        ).fetchone()[0]
        external_id = str(row["external_id"])
        if db.execute(
            "SELECT 1 FROM external_ids WHERE locator=? AND external_id=? AND molecule_id<>?",
            (locator, external_id, mid),
        ).fetchone():
            reg.issue(mid, src, index, "同一外部 ID 指向不同结构，保留所有来源版本")
        db.execute(
            "INSERT OR IGNORE INTO external_ids VALUES(?,?,?,?)",
            (locator, external_id, mid, src),
        )
    aliases = row.get("aliases") or []
    if isinstance(aliases, str):
        aliases = aliases.split("|")
    for alias in [name, *aliases]:
        if not isinstance(alias, str) or not alias.strip():
            continue
        if db.execute(
            "SELECT 1 FROM aliases WHERE name=? AND molecule_id<>?", (alias, mid)
        ).fetchone():
            reg.issue(mid, src, index, f"名称重叠，保留不同记录 {alias}")
        db.execute(
            "INSERT OR IGNORE INTO aliases VALUES(?,?,?,?)", (mid, alias, "name", src)
        )
    if verified and row.get("cas") and details:
        db.execute(
            "INSERT OR IGNORE INTO aliases VALUES(?,?,?,?)",
            (mid, row["cas"], "cas", src),
        )
    if row.get("role") and row.get("basis"):
        db.execute(
            "INSERT OR IGNORE INTO classes VALUES(?,?,?,?)",
            (mid, row["role"], row["basis"], src),
        )
    norm = reg.put((details["isomeric_smiles"] + "\n").encode()) if details else None
    transform = f"RDKit {rdBase.rdkitVersion}: sanitize, RemoveHs, canonical isomeric serialization; source retained"
    db.execute(
        "INSERT INTO structures(molecule_id,source,record,format,raw_hash,normalized_hash,transformation) VALUES(?,?,?,?,?,?,?)",
        (mid, src, index, fmt, digest, norm, transform if norm else "raw only"),
    )
    if status == "PENDING":
        reg.issue(mid, src, index, problem or "解析通过，结构来源待审核")
    if (
        (details or fmt == "pdb")
        and mol
        and mol.GetNumConformers()
        and mol.GetConformer().Is3D()
    ):
        geom = reg.put(Chem.MolToMolBlock(mol).encode())
        db.execute(
            "INSERT INTO geometries(molecule_id,file_hash,format,stage,source) VALUES(?,?,'mol','imported',?)",
            (mid, geom, src),
        )
    db.execute(
        "INSERT INTO imports(source,record,molecule_id,status,detail) VALUES(?,?,?,?,?)",
        (src, index, mid, status, problem),
    )
    return dict(molecule_id=mid, status=status)
