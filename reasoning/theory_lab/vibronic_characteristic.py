"""Thermal Condon characteristic function for rotated and displaced harmonic surfaces.

Return the vibrational number-state phase only. Add the specified 0-0 energy
as a separate scalar phase. Energies use eV and time uses inverse eV.
"""
import numpy as np


def harmonic_trace_parts(t, initial, final, rotation, displacement, thermal_energy):
    """Raw determinant arguments are unwrapped together across an ordered time grid.

    Coordinates use H=(p²+omega² q²)/2 with hbar=1; q_final=J q_initial+d.
    Combining the Mehler denominators with the determinants removes the poles of
    the separate kernels at vibrational revivals on the real time axis.
    """
    t=np.atleast_1d(np.asarray(t,dtype=float))
    wi=np.asarray(initial,dtype=float); wf=np.asarray(final,dtype=float)
    J=np.asarray(rotation); d=np.asarray(displacement)
    x=np.exp((-1/thermal_energy+1j*t[:,None])*wi)
    y=np.exp(-1j*t[:,None]*wf)
    xp=1+x; xm=1-x; yp=1+y; ym=1-y
    jp=J*(wi*xm)[:,None,:]; jm=J*(wi*xp)[:,None,:]
    rhs=wf*ym
    even=yp[:,:,None]*jp+(rhs[:,:,None]*J)*xp[:,None,:]
    odd=ym[:,:,None]*jm+((wf*yp)[:,:,None]*J)*xm[:,None,:]
    se,le=np.linalg.slogdet(even);so,lo=np.linalg.slogdet(odd)
    q=np.linalg.solve(even,(rhs*d)[:,:,None])[:,:,0]
    exponent=-np.sum((d@J)*(wi*xm)*q,axis=1)
    pref=len(wi)*np.log(2)+.5*np.sum(np.log(wi)+np.log(wf))+np.sum(np.log(-np.expm1(-wi/thermal_energy)))
    return pref-.5*(le+lo)+exponent.real,exponent.imag,np.angle(se*so)


def continuous_trace(parts):
    log_abs,disp_phase,det_phase=parts
    if abs(det_phase[0])>1e-7:raise ValueError('time grid must start at zero')
    phase=np.unwrap(det_phase)
    return np.exp(log_abs+1j*(disp_phase-.5*phase))
