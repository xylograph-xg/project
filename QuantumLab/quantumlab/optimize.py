"""ASE BFGS driven by analytic PySCF ground-state gradients."""

from ase import Atoms
from ase.calculators.calculator import Calculator, all_changes
from ase.optimize import BFGS
from ase.units import Hartree, Bohr


def minimum(g, profile, limits, ground):
    class ElectronicGradient(Calculator):
        implemented_properties = ["energy", "forces"]

        def calculate(self, atoms=None, properties=None, system_changes=all_changes):
            super().calculate(atoms, properties, system_changes)
            current = g | {"angstrom": self.atoms.positions.tolist()}
            self.mf = ground(current, profile, limits)
            self.results = dict(
                energy=self.mf.e_tot * Hartree,
                forces=-self.mf.nuc_grad_method().kernel() * Hartree / Bohr,
            )

    atoms = Atoms(
        g["symbols"], positions=g["angstrom"], calculator=ElectronicGradient()
    )
    opt = BFGS(atoms, logfile="optimization.log", trajectory="optimization.traj")
    options = profile["geometry_convergence"]
    if not opt.run(fmax=options["max_force_eV_A"], steps=options["max_steps"]):
        raise RuntimeError("geometry optimization failed force criterion")
    return atoms.calc.mf, g | {"angstrom": atoms.positions.tolist()}
