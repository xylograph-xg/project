"""TadfPL 原始数据、作者划分和分子特征。"""

import csv
import hashlib
import io
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

import numpy as np
from rdkit import Chem
from rdkit.Chem import rdFingerprintGenerator

ROOT = Path.home() / "process" / "nn"
REVISION = "64e0149317411e22280daa84b0b4bbd70f883d8c"
URL = (
    "https://raw.githubusercontent.com/Dingyun-Huang/"
    f"tadf-photoluminescence-ml-prediction/{REVISION}/src/data_processing/tadf_pl/raw/"
)
HASHES = {
    "TadfPL": "b1c66d73c2a551ed5a09a6a48ae65b951ac150615082c631af9717709a688baf",
    "train": "a63bdac21dc146f6e386e8cede7278e7580b2eac35e4dd7f96afa70e07bef4ab",
    "val": "7b21fa820fac0e57c1d7965db3317856ccc1c1e61ff6871b2652607743aab202",
    "test": "01f24b133425e1227e8ce1cbde96316bcf372ad9abd860b411031e93cbd53e19",
}
HC = 1239.842  # eV nm，与上游换算一致
MORGAN = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)


def read_table(name):
    path = ROOT / "raw" / f"{name}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        content = path.read_bytes()
    else:
        with urlopen(URL + path.name, timeout=45) as response:
            content = response.read()
    if hashlib.sha256(content).hexdigest() != HASHES[name]:
        raise ValueError(f"{path} 校验失败，请核对来源和缓存版本")
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(content)
        Path(tmp.name).replace(path)
    delimiter = "," if name == "TadfPL" else "|"
    return list(csv.DictReader(io.StringIO(content.decode()), delimiter=delimiter))


def molecule(smiles):
    if not smiles or any(c.isspace() for c in smiles):
        raise ValueError("请输入单个非空 SMILES，不能含空白字符")
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"无效 SMILES：{smiles}")
    return mol


def load_splits():
    records = {r["mol_id"]: r for r in read_table("TadfPL")}
    splits, excluded, owners = {}, {}, {}
    for name in ("train", "val", "test"):
        splits[name], excluded[name] = [], []
        for row in read_table(name):
            key = "tadf_" + row["_id"]
            if key not in records:
                excluded[name].append(key)
                continue
            source = records.pop(key)
            if (row["canonical_smiles"], row["solvent_smiles"], row["eV"]) != (
                source["canonical_smiles"], source["solvent"], source["pl"]
            ):
                raise ValueError(f"{key} 与汇总表不一致")
            canonical = Chem.MolToSmiles(molecule(row["canonical_smiles"]))
            if owners.setdefault(canonical, name) != name:
                raise ValueError(f"{key} 分子跨集合重复")
            splits[name].append(row)
    if records:
        raise ValueError(f"有 {len(records)} 条数据缺少划分")
    return splits, excluded


def features(smiles, solvent, solvents):
    fp = MORGAN.GetFingerprintAsNumPy(molecule(smiles))
    # 训练中未出现的溶剂在评估时用全零向量表示。
    return np.concatenate((fp, np.asarray(solvents) == solvent)).astype(float)
