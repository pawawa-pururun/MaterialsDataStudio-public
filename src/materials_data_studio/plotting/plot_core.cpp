// Portable C ABI. Callers retain immutable double buffers until plot_delete.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <memory>
#include <vector>
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

namespace {
using Index = int32_t;
struct Vertex { float x, y; uint32_t rgba; };
struct Series {
    const double *x, *y;
    Index n;
    bool sorted;
    std::vector<std::vector<Index>> levels;
    std::vector<Vertex> vertices;
    double mx=0,my=0;
    uint32_t color=0;

    Series(const double *xs, const double *ys, Index count)
        : x(xs), y(ys), n(count), sorted(true) {
        for (Index i=0; i<n; ++i)
            if (!std::isfinite(x[i]) || !std::isfinite(y[i]) || (i && x[i]<x[i-1])) {
                sorted=false;
                break;
            }
    }
    // Each level merges four consecutive buckets, keeping first, extrema
    // and last in acquisition order. Build only when an overview needs it.
    void extend() {
        const auto *prev = levels.empty() ? nullptr : &levels.back();
        Index count = prev ? Index(prev->size()) : n;
        auto at = [&](Index j){return prev ? (*prev)[j] : j;};
        std::vector<Index> next;
        next.reserve(count/4+4);
        for (Index i=0;i<count;i+=16) {
            Index end=std::min(count,i+16), low=at(i), high=low;
            for (Index j=i+1;j<end;++j) {
                Index k=at(j);
                if (y[k]<y[low]) low=k;
                if (y[k]>y[high]) high=k;
            }
            next.insert(next.end(),{at(i),std::min(low,high),std::max(low,high),at(end-1)});
        }
        levels.push_back(std::move(next));
    }
    void point(double x0,double y0) {
        if(vertices.size()>=3000000) throw 1;
        vertices.push_back({float(x0*mx-1),float(y0*my-1),color});
    }
    void segment(double a,double b,double c,double d,double radius) {
        double len=std::hypot(c-a,d-b);
        if (!(len>1e-8)) return;
        double nx=(b-d)*radius/len, ny=(c-a)*radius/len;
        // A small overlap closes cracks between adjacent MSAA quads.
        double cap=std::min(.45,radius)/len;
        double dx=(c-a)*cap, dy=(d-b)*cap;
        a-=dx; b-=dy; c+=dx; d+=dy;
        point(a+nx,b+ny); point(a-nx,b-ny); point(c+nx,d+ny);
        point(c+nx,d+ny); point(a-nx,b-ny); point(c-nx,d-ny);
    }
    void build(const double *v,int flags) {
        vertices.clear();
        const double left=v[0],right=v[1],bottom=v[2],top=v[3],width=v[4],height=v[5];
        mx=2/width; my=2/height; color=uint32_t(v[8]);
        const double sx=width/(right-left),sy=height/(top-bottom);
        Index first=0,last=n;
        if(sorted && !(flags&1)){
            first=std::max(0,int(std::lower_bound(x,x+n,std::min(left,right))-x)-1);
            last=std::min(n,Index(std::upper_bound(x,x+n,std::max(left,right))-x+1));
        }
        int level=0, stride=1;
        if(sorted && !(flags&7)){
            while ((last-first)/stride > std::max(32.,width*((flags&8)?2:6))) {
                if (int(levels.size())<=level) extend();
                ++level; stride*=4;
            }
        }
        const auto *ids=level ? &levels[level-1] : nullptr;
        if(ids){
            first=first/stride/4*4;
            last=std::min(Index(ids->size()),Index((last/stride/4+1)*4));
        }
        double a=0,b=0,phase=0;
        const double dash = flags&16 ? 4 : 1;
        const double period = (dash+2)*v[6];
        bool active=false;
        for(Index j=first;j<last;++j){
            Index i=ids ? (*ids)[j] : j;
            double c=(((flags&1)?std::log10(x[i]):x[i])-left)*sx;
            double d=(((flags&2)?std::log10(y[i]):y[i])-bottom)*sy;
            if(!std::isfinite(c)||!std::isfinite(d)){ active=false; phase=0; continue; }
            if(flags&4){
                if(c>=-v[7] && c<=width+v[7] && d>=-v[7] && d<=height+v[7])
                    segment(c,d-v[7]/2,c,d+v[7]/2,v[6]/2);
            } else if(active && std::max(a,c)>=-v[6] && std::min(a,c)<=width+v[6]
                && std::max(b,d)>=-v[6] && std::min(b,d)<=height+v[6]){
                if(flags&48) {
                    const double length=std::hypot(c-a,d-b);
                    if(length>1000000 || period<.01) throw 1;
                    for(double t=-phase;t<length;t+=period){
                        const double l=std::max(0.,t)/length;
                        const double r=std::min(length,t+dash*v[6])/length;
                        if(l<r) segment(a+l*(c-a),b+l*(d-b),a+r*(c-a),b+r*(d-b),v[6]/2);
                    }
                    phase=std::fmod(phase+length,period);
                } else segment(a,b,c,d,v[6]/2);
            }
            active=true; a=c; b=d;
        }
    }
};
}

API Series *plot_create(const double *x,const double *y,int n) noexcept {
    try { return n>0 && n<1000000000 && x && y ? new Series(x,y,n) : nullptr; }
    catch(...){return nullptr;}
}
API void plot_delete(Series *s){delete s;}
API int plot_vertices(Series *s,const double *view,int flags,const Vertex **out) noexcept {
    try {
        s->build(view,flags);
        *out=s->vertices.data();
        return int(s->vertices.size());
    } catch(...){return -1;}
}
API int plot_nearest(const Series *s,double x) {
    if(s->sorted){
        auto i=std::lower_bound(s->x,s->x+s->n,x)-s->x;
        if(i==s->n || (i && x-s->x[i-1]<=s->x[i]-x)) --i;
        return int(i);
    }
    int best=-1;
    double distance=std::numeric_limits<double>::infinity();
    for(int i=0;i<s->n;++i) if(std::isfinite(s->y[i]) && std::abs(x-s->x[i])<distance){
        distance=std::abs(x-s->x[i]); best=i;
    }
    return best;
}
API int plot_ticks(double lo,double hi,double step,double *ticks,int capacity){
    if(!(step>0 && hi>lo) || !std::isfinite(lo+hi+step)) return 0;
    int count=0;
    double start=std::ceil(lo/step);
    while(count<capacity && (start+count)*step<=hi){
        ticks[count]=(start+count)*step;
        ++count;
    }
    return count;
}
