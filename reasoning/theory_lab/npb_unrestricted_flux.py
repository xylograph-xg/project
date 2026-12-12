"""Exact two-moment cell enclosure for unobserved encounter flux in finite gates."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import heapq
import itertools

import numpy as np
from scipy.optimize import brentq, linprog
from scipy.special import exprel

from theory_lab.npb_lifetime_gates import pure_yield, raw_gates
from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_step_flux import write_receipt


class FluxCells:
    def __init__(self, gates):
        self.gates = gates
        self.edges = gates.edges()
        left, right = self.edges[:-1], self.edges[1:]
        self.left = np.repeat(left,2)
        self.right = np.repeat(right,2)
        self.nodes = np.stack([left,right],axis=1).ravel()
        self.width = gates.stop-gates.start
        self.direct = np.repeat(gates.membership(self.edges),2,axis=1)/self.width[:,None]
        self.ph, self.df = gates.ph, ~gates.ph
        # Finite, disjoint emitting rectangles within each open cell.
        strip = np.repeat(np.diff(self.edges)*.002,2)
        self.open = np.where(np.arange(len(strip))%2==0,self.left,self.right-strip)
        self.close = self.open+strip

    def kernel(self, k, finite=False):
        nodes = self.nodes
        if finite:
            h = self.close-self.open
            if k==0:
                nodes = self.open+h/2
            elif k*max(h)<1e-5:
                nodes = self.open+h*(.5+k*h/24)
            else:
                nodes = self.open+np.log(exprel(k*h))/k
        left = np.maximum(0.,nodes-self.gates.start[:,None])
        right = np.maximum(0.,nodes-self.gates.stop[:,None])
        response = (left*exprel(k*left)-right*exprel(k*right))/self.width[:,None]
        terminal = np.exp(k*(self.edges[-1]-self.gates.stop))*exprel(k*self.width)
        return np.c_[terminal,response][self.ph]/self.gates.value[self.ph,None]

    def matrices(self,klo,khi=None,finite=False):
        low=self.kernel(klo,finite)
        high=self.kernel(khi) if khi is not None else low
        df=self.direct[self.df]/self.gates.value[self.df,None]
        df=np.c_[np.zeros(len(df)),df]
        matrix=np.vstack([low,-high,df,-df])
        scale=np.maximum(1.,abs(matrix).max(axis=0))
        return matrix/scale,scale

    def solve(self,matrices,eps,witness=False):
        mat,scale=matrices
        ng=sum(self.ph)
        nf=sum(self.df)
        c=np.r_[np.zeros(2*ng),-(1+eps)*np.ones(nf),(1-eps)*np.ones(nf)]
        rhs=np.r_[(1+eps)*np.ones(ng),-(1-eps)*np.ones(ng),np.zeros(2*nf)]
        solution=linprog(np.r_[np.zeros(len(scale)),-1. if witness else 0.],
                         A_ub=np.c_[mat,c], b_ub=rhs, method='highs',
                         options={'primal_feasibility_tolerance':1e-9,
                                  'dual_feasibility_tolerance':1e-9})
        if solution.status not in (0,2):
            solution=linprog(np.r_[np.zeros(len(scale)),-1. if witness else 0.],
                             A_ub=np.c_[mat,c], b_ub=rhs, method='highs-ipm',
                             options={'presolve':False,'ipm_optimality_tolerance':1e-10})
        if solution.status==2:
            return None
        if not solution.success:
            if witness:
                raise RuntimeError(solution.message)
            # Unresolved feasibility can only weaken the relaxation's lower bound.
            return np.full(len(scale)+1,np.nan)
        return np.r_[solution.x[:-1]/scale,solution.x[-1]]

    def threshold(self, bounds, finite=False):
        matrices=self.matrices(*bounds,finite=finite)
        low,high=0.,.20
        assert self.solve(matrices,high) is not None
        for _ in range(21):
            mid=(low+high)/2
            if self.solve(matrices,mid) is None:
                low=mid
            else:
                high=mid
        return low,high

    def witness(self,k,eps):
        mat=self.matrices(k,finite=True)
        result=self.solve(mat,eps+2e-7,witness=True)
        if result is None or result[-1]<=0:
            raise RuntimeError("A strictly positive conversion is required for a witness")
        terminal, mass, c=result[0],result[1:-1],result[-1]
        ph_pred=self.kernel(k,True)@result[:-1]
        df_pred=(self.direct@mass)[self.df]/(c*self.gates.value[self.df])
        mask=mass>0
        return dict(k_per_ms=k,constant_conversion=c,terminal_ph=terminal,
                    eps=max(max(abs(ph_pred-1)),max(abs(df_pred-1))),
                    max_df_flux=max(mass/(self.close-self.open))/c,
                    flux_strips_ms=np.c_[self.open[mask],self.close[mask]].tolist(),
                    collision_loss_mass=mass[mask].tolist(),
                    ph_relative_predictions=ph_pred.tolist(),df_relative_predictions=df_pred.tolist())


def run(centered):
    gates=raw_gates(centered)
    cells=FluxCells(gates)
    initial=cells.witness(1e-8,cells.threshold([1e-8],True)[1]+1e-5)
    kmax=brentq(lambda k:pure_yield(gates,k)['eps']-initial['eps']-1e-6,0.,.02)
    best=initial
    serial=itertools.count()
    heap=[(cells.threshold([0.,kmax])[0],next(serial),0.,kmax)]
    count=0
    while heap and best['eps']-heap[0][0]>1.8e-5 and count<150:
        bound,_,lo,hi=heapq.heappop(heap)
        mid=(lo+hi)/2
        w=cells.witness(mid,cells.threshold([mid],True)[1]+1e-5)
        if w['eps']<best['eps']:
            best=w
        for pair in ([lo,mid],[mid,hi]):
            floor=cells.threshold(pair)[0]
            heapq.heappush(heap,(floor,next(serial),*pair))
        count+=2
    return dict(centered=centered, arbitrary_nonnegative_flux=True, zero_spectral_leak=True,
                lower_eps=heap[0][0], feasible_eps=best['eps'], k_upper_for_better_history=kmax,
                target_gap=1.8e-5, done=bool(best["eps"]-heap[0][0] <= 1.8e-5), intervals_evaluated=count, witness=best)


if __name__=='__main__':
    results=[run(centered) for centered in (False,True)]
    write_receipt(OUT/'unrestricted-flux.json',results)
