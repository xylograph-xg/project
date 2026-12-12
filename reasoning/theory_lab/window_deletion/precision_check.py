"""Independent 55-digit bin integrals from matrix exponentials, without eigenspectra."""
import json
from research_paths import RESEARCH
import mpmath as mp

mp.mp.dps=55
RUN=RESEARCH / "triplet-ptz-vibronics/morning-20261203"


def matrix(values):
    return mp.matrix([[mp.mpf(str(v)) for v in row] for row in values])


def generator(j,loss):
    return mp.diag([sum(j[:,i])+loss[i] for i in range(j.cols)])-j


def matrix_lifetime(K,read,start,width,count):
    init=mp.zeros(K.rows,1)
    init[0]=1
    B=mp.expm(-K*width)
    t=mp.expm(-K*start)*init
    integ=mp.lu_solve(K.T,read).T*(mp.eye(K.rows)-B)
    values=[]
    for i in range(count):
        values.append((integ*t)[0])
        t=B*t
    times=[mp.mpf(start)+(i+mp.mpf('.5'))*width for i in range(count)]
    centre=sum(times)/count
    return -sum((x-centre)**2 for x in times)/sum((x-centre)*mp.log(y) for x,y in zip(times,values))


def verify(j,loss,c,start,width,count,ref):
    K=generator(j,loss)
    h=K.rows-1
    static=K[:h,:h]-K[:h,h:h+1]*K[h:h+1,:h]/K[h,h]
    hard=generator(j[:h,:h],loss[:h,:])
    y={}
    for key,A in [("full",K),("static",static),("hard",hard)]:
        val=matrix_lifetime(A,c[:A.rows,:],start,width,count)
        err=float(val/float(ref[key])-1)
        assert abs(err)<4e-7
        y[key]=dict(multiprecision_us=mp.nstr(val,24),relative_to_spectral=err)
    return y


def main():
    output={}
    rates=json.loads((RUN.parent.parent/"triplet-exchange-response/rates-input.json").read_text())["materials"]
    audit=json.loads((RUN/"channel-audit.json").read_text())
    labels=["S1","S2","T1","T2"]
    for row in audit:
        name=row["source"]
        rad,nr,n2={"DQAO":(6.46e7,1.88e7,1.12e6),"DABNA-1":(9.05e7,2.02e7,5.88e6)}[name]
        j=mp.zeros(4);tab=rates[name]
        for edge,k in tab["internal"].items():
            a,b=edge.split("-")
            j[labels.index(b),labels.index(a)]=mp.mpf(str(k))/1000000
        loss=mp.matrix([rad+nr,n2,*tab["triplet_loss"]])/1000000
        c=mp.matrix([rad,0,0,0])/1000000
        refs={tag:v["primary_us"] for tag,v in row["predictions"].items()}
        output[name]=verify(j,loss,c,1,1,29,refs)
    for row in json.loads((RUN/"hu-prediction.json").read_text()):
        j=matrix(row["jumps_per_us"])
        loss=mp.matrix([mp.mpf(str(v)) for v in row["total_loss_per_us"]])
        # For a single fluorescent state a common multiplicative factor cancels from the slope.
        output[row["sample"]]=verify(j,loss,mp.matrix([1,0,0]),10,5,18,
                                     row["readouts"]["fluorescence"]["lifetime_us"])
    (RUN/"precision.json").write_text(json.dumps(output,indent=2)+"\n")
    print("15 spectra checked; max relative difference",
          max(abs(y["relative_to_spectral"]) for x in output.values() for y in x.values()))


if __name__=="__main__":
    main()
