// Continuous-time Miller-Abrahams walks in a fixed 3-D Gaussian energy landscape.
// One independent site-energy field and one independent clock stream per trajectory.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

using Key = int64_t;
constexpr Key pitch = Key{1} << 20;
constexpr Key origin = (Key{1} << 19) * (1 + pitch + pitch*pitch);
constexpr double sigma = 43.0;          // meV
constexpr double t0 = 257e-9;           // seconds per bare attempt
constexpr double kB = 0.08617333262;    // meV/K
constexpr double pi = 3.14159265358979323846;
constexpr int nbins = 502;              // two overflow bins, 500 one-meV intervals
constexpr int max_strong = 18;
const std::vector<double> times_ms{.3,.5,.75,1,1.5,2,3,5,7.5,10,15,20,30,40,50,75,105,150,200,250,320,400,500};

uint64_t mix(uint64_t v) {
    v = (v ^ (v >> 30))*UINT64_C(0xbf58476d1ce4e5b9);
    v = (v ^ (v >> 27))*UINT64_C(0x94d049bb133111eb);
    return v ^ (v >> 31);
}

double uniform(uint64_t bits) {
    // Exactly between zero and one (52 significant random bits).
    return (static_cast<double>(bits >> 12)+.5)*0x1.0p-52;
}

struct Link { Key shift; double weight; };
struct Catalog {
    std::vector<Link> strong, soft;
    std::vector<double> soft_cdf;
    double soft_sum = 0;
    Catalog(const std::string& model, double alpha) {
        int radius = model=="dexter" ? 8 : 2;
        double total = 0;
        for(int x=-radius; x<=radius; ++x)
        for(int y=-radius; y<=radius; ++y)
        for(int z=-radius; z<=radius; ++z) {
            int d2=x*x+y*y+z*z;
            if(d2==0 || d2>radius*radius) continue;
            double w = 0.;
            if(d2==1) w=1.;
            else if(model=="shell" && d2==2) w=.08;
            else if(model=="dexter") w=std::exp(-alpha*(std::sqrt(d2)-1.));
            if(w==0.) continue;
            Link edge{x+pitch*y+pitch*pitch*z, w};
            (d2<=2 ? strong : soft).push_back(edge);
            total+=w;
        }
        for(auto& edge:strong) edge.weight/=total;
        for(auto& edge:soft) {
            edge.weight/=total;
            soft_sum+=edge.weight;
            soft_cdf.push_back(soft_sum);
        }
        if(strong.size()>max_strong) throw std::logic_error("strong catalog");
    }
};

struct Local {
    double energy = 0., rate = 0.;
    std::array<double,max_strong> cdf{};
};

class Field {
    const Catalog& edges;
    uint64_t seed;
    double theta, correlation_mix;
    std::unordered_map<Key,Local> cache;
    double noise(Key key) const {
        uint64_t bits=mix(static_cast<uint64_t>(key)^seed);
        return std::sqrt(-2*std::log(uniform(bits))) *
               std::cos(2*pi*uniform(mix(bits+UINT64_C(0x9e3779b97f4a7c15))));
    }
public:
    Field(const Catalog& edges_, uint64_t s, double T, double gamma):
        edges(edges_),seed(s),theta(kB*T),correlation_mix(gamma) {}
    double energy(Key key) const {
        double v=noise(key);
        if(correlation_mix!=0.) {
            double neighbors=0;
            for(Key step : {Key{1}, pitch, pitch*pitch}) neighbors+=noise(key-step)+noise(key+step);
            v=(v+correlation_mix*neighbors)/std::sqrt(1+6*correlation_mix*correlation_mix);
        }
        return sigma*v;
    }
    double accept(double delta) const {
        if(delta<=0) return 1.;
        return theta==0 ? 0. : std::exp(-delta/theta);
    }
    const Local& local(Key key) {
        auto insertion=cache.try_emplace(key);
        auto& site=insertion.first->second;
        if(insertion.second) {
            site.energy=energy(key);
            for(size_t j=0; j<edges.strong.size(); ++j) {
                const auto& edge=edges.strong[j];
                site.rate+=edge.weight*accept(energy(key+edge.shift)-site.energy);
                site.cdf[j]=site.rate;
            }
        }
        return site;
    }
};

struct Gate {
    std::array<long,nbins> hist{};
    double energy=0, square=0, msd=0;
    uint64_t nohop=0, at_origin=0, hops=0;
    void sample(Key key, double e, uint64_t n) {
        int bin=std::clamp(static_cast<int>(std::floor(e+300))+1, 0, nbins-1);
        ++hist[bin];
        energy+=e;
        square+=e*e;
        hops+=n;
        nohop+=n==0;
        at_origin+=key==origin;
        for(int j=0; j<3; ++j) {
            double coord=(key & (pitch-1))-pitch/2;
            msd+=coord*coord;
            key>>=20;
        }
    }
};

int main(int argc, char** argv) {
    if(argc!=7) { std::cerr<<"model T gamma alpha first_path count\n"; return 2; }
    std::string model=argv[1];
    double T=std::stod(argv[2]), gamma=std::stod(argv[3]), alpha=std::stod(argv[4]);
    uint64_t first=std::stoull(argv[5]), n=std::stoull(argv[6]);
    if((model!="nearest" && model!="shell" && model!="dexter") || T<0 || alpha<=0 || !n) return 2;
    Catalog edges(model,alpha);
    std::vector<Gate> stats(times_ms.size());
    for(uint64_t id=first; id-first<n; ++id) {
        Field field(edges,mix(id+UINT64_C(0x712f8478dbec0991)),T,gamma);
        std::mt19937_64 rng(mix(id+UINT64_C(0x154343cd75ab1234)));
        Key key=origin;
        double time=0.;
        size_t gate=0;
        uint64_t hops=0;
        while(gate<times_ms.size()) {
            const Local& here=field.local(key);
            double rate=here.rate+edges.soft_sum;
            double next=rate==0 ? std::numeric_limits<double>::infinity() :
                                time - std::log(uniform(rng())) / rate;
            while(gate<times_ms.size() && times_ms[gate]*.001/t0<=next) {
                stats[gate++].sample(key,here.energy,hops);
            }
            if(gate==times_ms.size()) break;
            double choice=uniform(rng())*rate;
            if(choice<here.rate) {
                auto end=here.cdf.begin()+edges.strong.size();
                auto j=std::upper_bound(here.cdf.begin(),end,choice)-here.cdf.begin();
                key+=edges.strong[j].shift;
                ++hops;
            } else {
                auto j=std::lower_bound(edges.soft_cdf.begin(),edges.soft_cdf.end(),
                                        uniform(rng())*edges.soft_sum)-edges.soft_cdf.begin();
                Key target=key+edges.soft[j].shift;
                if(uniform(rng())<=field.accept(field.energy(target)-here.energy)) {
                    key=target;
                    ++hops;
                }
            }
            time=next;
        }
    }
    std::cout<<std::setprecision(15);
    for(size_t g=0; g<stats.size(); ++g) {
        auto& s=stats[g];
        std::cout<<times_ms[g]<<' '<<n<<' '<<s.energy<<' '<<s.square<<' '<<s.nohop
                 <<' '<<s.at_origin<<' '<<s.hops<<' '<<s.msd;
        for(auto v:s.hist) std::cout<<' '<<v;
        std::cout<<'\n';
    }
}

