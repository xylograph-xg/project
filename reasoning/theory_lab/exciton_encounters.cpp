// Coupled independent, coalescing and annihilating paths on one periodic film model.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <queue>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

using RNG=std::mt19937_64;
constexpr double kb=.08617333262, sigma=43., wait_ms=.000257;
constexpr int bins=502;
const std::array<double,4> fractions{.0005,.002,.01,.04};
const std::array<double,12> gates{.5,1,2,5,10,20,30,50,75,105,250,400};
enum Reaction {pass, keep_resident, remove_both};

double uniform(RNG& rng) { return (static_cast<double>(rng()>>12)+.5)*0x1.0p-52; }

struct Site {
    double e=0, rate=0;
    int count=0;
    std::array<int,18> target{};
    std::array<double,18> cdf{};
};
struct Condition {
    int n, encounters=0, single=0;
    Reaction rule;
    std::vector<int> occupant;
    std::vector<bool> alive;
    Condition(int m, Reaction type, int volume, const std::vector<int>& init):
        n(m),rule(type),occupant(type==pass?0:volume,-1),alive(m,true) {
        if(rule!=pass) for(int j=0;j<n;++j) occupant[init[j]]=j;
    }
    void react(int j,int from,int to) {
        if(j>=n || !alive[j])return;
        if(rule!=pass) occupant[from]=-1;
        if(to<0) {alive[j]=false; ++single; return;}
        if(rule==pass)return;
        int other=occupant[to];
        if(other<0) occupant[to]=j;
        else {
            ++encounters;
            alive[j]=false;
            if(rule==remove_both) {alive[other]=false; occupant[to]=-1;}
        }
    }
};
struct Walker { int site; double death; RNG rng; };
struct Event {
    double time; int id;
    bool operator<(const Event& other) const {return time>other.time;}
};

int main(int argc,char** argv) {
    if(argc!=7) {std::cerr<<"L T second_shell_fraction lifetime_ms seed count\n";return 2;}
    int length=std::stoi(argv[1]), temperature=std::stoi(argv[2]);
    double second=std::stod(argv[3]), lifetime=std::stod(argv[4]);
    uint64_t first=std::stoull(argv[5]); int nrep=std::stoi(argv[6]);
    if(length<6 || length>100 || temperature<=0 || second<0 || lifetime<=0 || nrep<=0) return 2;
    int volume=length*length*length;
    constexpr int columns=6+bins;
    std::vector<std::array<double,columns>> output(gates.size()*fractions.size()*3);
    for(int rep=0; rep<nrep; ++rep) {
        uint64_t key=first+rep;
        RNG morphology(key+UINT64_C(0x5faf3961d1a71));
        std::normal_distribution<double> gaussian(0,sigma);
        std::vector<Site> sites(volume);
        for(auto& s:sites)s.e=gaussian(morphology);
        auto wrap=[&](int x) {return (x+length)%length;};
        for(int i=0;i<volume;++i) {
            int x=i%length,y=i/length%length,z=i/length/length;
            auto& site=sites[i];
            for(int dx=-1;dx<=1;++dx)for(int dy=-1;dy<=1;++dy)for(int dz=-1;dz<=1;++dz) {
                int d=dx*dx+dy*dy+dz*dz;
                if(d!=1 && !(d==2 && second>0))continue;
                int target=wrap(x+dx)+length*(wrap(y+dy)+length*wrap(z+dz));
                double acceptance=std::exp(-std::max(0.,sites[target].e-site.e)/(kb*temperature));
                site.rate+=acceptance*(d==1?1.:second)/((6+12*second)*wait_ms);
                site.target[site.count]=target;site.cdf[site.count++]=site.rate;
            }
        }
        std::vector<int> initial(volume);
        std::iota(initial.begin(),initial.end(),0);
        std::shuffle(initial.begin(),initial.end(),morphology);
        std::vector<Condition> cases;
        for(double f:fractions) for(Reaction rule : {pass,keep_resident,remove_both})
            cases.emplace_back(std::max(1,static_cast<int>(std::round(f*volume))),rule,volume,initial);
        int max_n=cases.back().n;
        std::vector<Walker> particles; particles.reserve(max_n);
        std::priority_queue<Event> events;
        auto schedule=[&](int j,double t) {
            auto& p=particles[j];
            double next=t-std::log(uniform(p.rng))/sites[p.site].rate;
            events.push({std::min(p.death,next),j});
        };
        for(int j=0;j<max_n;++j) {
            RNG rng;
            std::seed_seq seed{static_cast<uint32_t>(key),static_cast<uint32_t>(key>>32),
                               static_cast<uint32_t>(j),uint32_t{0x9da64173}};
            rng.seed(seed);
            double death=-lifetime*std::log(uniform(rng));
            particles.push_back({initial[j],death,std::move(rng)});
            schedule(j,0.);
        }
        for(size_t g=0;g<gates.size();++g) {
            while(!events.empty() && events.top().time<=gates[g]) {
                Event ev=events.top();events.pop();
                auto& p=particles[ev.id];
                int dest=-1;
                if(ev.time<p.death) {
                    const Site& site=sites[p.site];
                    int link=std::upper_bound(site.cdf.begin(),site.cdf.begin()+site.count,
                                              uniform(p.rng)*site.rate)-site.cdf.begin();
                    dest=site.target[link];
                }
                for(auto& c:cases)c.react(ev.id,p.site,dest);
                p.site=dest;
                if(dest>=0)schedule(ev.id,ev.time);
            }
            for(size_t ci=0;ci<cases.size();++ci) {
                auto& c=cases[ci];
                auto& row=output[g*cases.size()+ci];
                int alive=0;
                for(int j=0;j<c.n;++j) if(c.alive[j]) {
                    double e=sites[particles[j].site].e;
                    int bin=std::clamp(static_cast<int>(std::floor(e+300))+1,0,bins-1);
                    ++row[6+bin];
                    row[4]+=e; row[5]+=e*e;
                    ++alive;
                }
                if(alive+c.single+c.encounters*(c.rule==remove_both?2:1)!=c.n)
                    throw std::logic_error("particle balance");
                row[0]+=c.n;row[1]+=alive;row[2]+=c.single;row[3]+=c.encounters;
            }
        }
    }
    std::cout<<std::setprecision(15);
    for(auto& row:output) {
        for(auto v:row)std::cout<<v<<' ';
        std::cout<<'\n';
    }
}
