"""An external sheet and a local cloud with the same total charge and loss field."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.integrate import quad
from scipy.optimize import brentq
from quenching_charge import Film, OUT, ETL, SHEETS, optical_constants, pump


def main():
    film=Film()
    nk=optical_constants()
    sensors=film.sensors([pump(nk[nm],nm,angle,ETL[0],film.x) for nm,angle in [(405,45),(405,0),(365,0)]])
    sigma=SHEETS[0]*.01  # nm^-2
    k_local=300.  # nm^3/us; 3e-13 cm^3/s
    def rates(a):
        shape=(film.x+a)**-4
        density=sigma*shape/(film.w@shape)
        return k_local*density

    out=[]
    for target in (.267,.256):
        a=brentq(lambda a:film.direct(sensors[:1],rates(a))[0]-target,.5,10)
        integral=film.w@((film.x+a)**-4)
        coeff=2*k_local/(np.pi*integral)
        q_plane=np.array([quad(lambda r:2*np.pi*r/(r*r+(a+x)**2)**3,
                               0,np.inf,epsabs=1e-14)[0]*coeff*sigma for x in film.x])
        local=rates(a)
        losses=film.direct(sensors,q_plane)
        np.testing.assert_allclose(q_plane,local,rtol=1e-9,atol=1e-12)
        np.testing.assert_allclose(losses,film.direct(sensors,local),atol=1e-10)
        out.append(dict(reference_loss=target,sheet_offset_nm=a,dipole_coeff_nm6_us=coeff,
                        local_fraction_beyond_2nm=float(film.w[film.x>2]@local[film.x>2]/(local@film.w)),
                        max_rate_error=float(np.max(np.abs(q_plane-local))),losses=losses.tolist()))
    (OUT/'nonlocal.json').write_text(json.dumps(out,indent=2)+'\n')
    print(out)


if __name__ == "__main__":
    main()
