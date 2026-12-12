"""Resolve stationary point polarons in the plane of the archived ten-nanometre film."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import json

import numpy as np
from scipy.fft import dct, idct, irfft2, rfft2
from scipy.linalg import solve_banded
from scipy.sparse.linalg import LinearOperator, cg
from scipy.special import kv

from quenching_bounds import ETL, optical_constants, pump
from quenching_charge import SHEETS
from quenching_pilot import columns
from . import RUN

OUT = RUN.parent / "quench-lateral"
DZ_DIFFUSION = 20.0


def depth_inputs(nz):
    z = (np.arange(nz) + 0.5) * 10 / nz
    optics = columns("optical-simulation-data.csv")
    rate, tau, escape = [np.interp(z, 10 * optics[0], row) for row in optics[6:9]]
    generation = pump(optical_constants()[405], 405, 45, ETL[0], z)
    return z, 1e-6 / tau, rate * escape * 1e-6, generation


def point_sheet(nx, nz, n_holes, seed):
    if nx % 2 != 1:
        raise ValueError("Use an odd lateral grid so paired Fourier modes have the same cutoff.")
    z, *_ = depth_inputs(nz)
    sigma = 0.01 * SHEETS[0]
    box = np.sqrt(n_holes / sigma)
    spec = json.loads((RUN / "nonlocal.json").read_bytes())[0]
    gap = spec["sheet_offset_nm"] + z
    mean = np.pi * sigma * spec["dipole_coeff_nm6_us"] / (2 * gap**4)
    # Fourier integral of (r²+g²)^-3, divided by its zero mode, equals (kg)^2 K_2(kg)/2.
    # The structure factor is computed at the particles' continuous positions.
    phases = np.random.default_rng(seed).uniform(0, 2*np.pi, size=(2, n_holes))
    kx, ky = np.fft.fftfreq(nx)*nx, np.fft.rfftfreq(nx)*nx
    structure = np.exp(-1j*kx[:, None]*phases[0]) @ np.exp(-1j*phases[1,:,None]*ky)
    kg = 2*np.pi/box * np.hypot(kx[:,None], ky)[None,:,:] * gap[:,None,None]
    nonzero = kg > 0
    kernel = np.ones_like(kg)
    kernel[nonzero] = 0.5 * kg[nonzero]**2 * kv(2, kg[nonzero])
    q = mean[:,None,None] * irfft2(kernel*structure, s=(nx,nx), axes=(1,2))*nx**2/n_holes
    if q.min() < 0:
        raise ValueError("Negative truncated kernel. Refine the lateral grid.")
    np.testing.assert_allclose(q.mean(axis=(1,2)), mean, rtol=1e-13)
    return box, q


def solve_1d(rate, source, step, s=0.):
    stiffness = DZ_DIFFUSION / step**2
    band = np.zeros((3,len(rate)))
    band[0,1:] = band[2,:-1] = -stiffness
    band[1] = rate + s + 2*stiffness
    band[1,[0,-1]] -= stiffness
    return solve_banded((1,1), band, source)


def solve_3d(rate, source, dz, dx, diffusion, s):
    nz,nx,_ = rate.shape
    az, ax = DZ_DIFFUSION / dz**2, diffusion / dx**2
    def multiply(flat):
        h = flat.reshape(rate.shape)
        out = (rate+s)*h
        jumps = az*(h[1:] - h[:-1])
        out[1:] += jumps
        out[:-1] -= jumps
        if ax:
            for j in (1,2):
                out += ax*(2*h - np.roll(h,1,axis=j) - np.roll(h,-1,axis=j))
        return out.ravel()

    freq = np.sin(np.pi*np.arange(nx)/nx)**2
    d = (rate.mean()+s + 4*az*np.sin(np.pi*np.arange(nz)/(2*nz))[:,None,None]**2
         + 4*ax*(freq[:,None]+freq[None,:nx//2+1]))
    def precondition(flat):
        modes = dct(flat.reshape(rate.shape), type=2, axis=0, norm="ortho")
        xy = rfft2(modes, axes=(1,2))
        wave = irfft2(xy/d, s=(nx,nx), axes=(1,2))
        return idct(wave, type=2, axis=0, norm="ortho").ravel()

    size = rate.size
    op = LinearOperator((size,size), matvec=multiply, dtype=float)
    pre = LinearOperator(op.shape, matvec=precondition, dtype=float)
    forcing = source[:,None,None] if source.ndim == 1 else source
    rhs = np.broadcast_to(forcing, rate.shape).ravel()
    h, info = cg(op,rhs,M=pre,rtol=2e-11,atol=0.,maxiter=180)
    residual = np.linalg.norm(multiply(h)-rhs)/np.linalg.norm(rhs)
    if info or residual>1e-9:
        raise RuntimeError(f"Solver residual {residual}, exit {info}")
    return h.reshape(rate.shape), residual


def observe(q,box,diffusion,s):
    nz,nx,_ = q.shape
    z, k0, detect, generation = depth_inputs(nz)
    dz = 10 / nz
    h, residual = solve_3d(q+k0[:,None,None],detect,dz,box/nx,diffusion,s)
    hbar = h.mean(axis=(1,2))
    qeff = (q*h).mean(axis=(1,2)) / hbar
    h1 = solve_1d(k0+qeff,detect,dz,s)
    np.testing.assert_allclose(h1,hbar,rtol=2e-10)
    t = np.mean(h*h)
    b = np.mean(detect*hbar)
    v = np.mean((h-hbar[:,None,None])**2)
    np.testing.assert_allclose(v, t-np.mean(hbar**2), atol=t*1e-14)
    baseline = solve_1d(k0,detect,dz,s)
    homogeneous = solve_1d(k0+q.mean(axis=(1,2)),detect,dz,s)
    normalization = generation @ baseline
    frac_loss = 1-generation@hbar/normalization
    homogeneous_loss = 1-generation@homogeneous/normalization
    if homogeneous_loss < frac_loss-1e-10:
        raise ValueError("Violation of intensity convexity under lateral translations.")
    bounds = {}
    # The mean over the whole 3D volume sets the inner product normalization.
    energy = (b - (s+k0.min())*t)/DZ_DIFFUSION
    for bins in (1,2,4,8,nz):
        if nz % bins:
            continue
        n = nz//bins
        gap = t-np.mean(hbar.reshape(bins,n).mean(axis=1)**2)
        inverse_lambda = 0. if n==1 else (dz/(2*np.sin(np.pi/(2*n))))**2
        lower = max(0., gap-inverse_lambda*energy)
        if lower>v+1e-14 or gap<v-1e-14:
            raise ValueError("Depth resolution bound failed.")
        bounds[bins]=[lower/t,gap/t]
    return dict(s=s,relative_residual=residual,mean_rate=q.mean(axis=(1,2)).tolist(),
                qeff=qeff.tolist(),hbar=hbar.tolist(),B=b,T=t,V=v,variance_fraction=v/t,
                bin_bounds=bounds,loss=frac_loss,homogeneous_loss=homogeneous_loss)


def run(nx,nz,holes,seed,diffusions,shifts):
    box,q = point_sheet(nx,nz,holes,seed)
    rows=[]
    for diffusion in diffusions:
        for s in shifts:
            row=observe(q,box,diffusion,s)
            row["D_parallel"]=diffusion
            rows.append(row)
    return dict(nx=nx,nz=nz,holes=holes,seed=seed,box_nm=box,rows=rows)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--nx",type=int,default=49)
    p.add_argument("--nz",type=int,default=24)
    p.add_argument("--holes",type=int,default=64)
    p.add_argument("--seed",type=int,default=20261201)
    p.add_argument("--D",type=float,nargs="+",default=[0.,20.,100.])
    p.add_argument("--s",type=float,nargs="+",default=[0.,1.,5.])
    opt=p.parse_args()
    result=run(opt.nx,opt.nz,opt.holes,opt.seed,opt.D,opt.s)
    tag=f"sheet-{opt.holes}-{opt.nx}-{opt.nz}-{opt.seed}"
    tag+="-D"+"_".join(f"{x:g}" for x in opt.D)+"-s"+"_".join(f"{x:g}" for x in opt.s)
    (OUT/(tag+".json")).write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(tag,[(r['D_parallel'],r['s'],round(r['variance_fraction'],6),round(r['loss'],5))
               for r in result['rows']])
