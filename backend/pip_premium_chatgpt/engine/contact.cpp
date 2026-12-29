// Triangle checks in LDraw units. Accept face/edge contact, reject transverse
// crossings. An aligned stud may penetrate ONLY its registered clutch volume.
#include <algorithm>
#include <cmath>
#include <vector>
using namespace std;
namespace {
constexpr double eps = 0.005; // 2 micrometres, below the old 0.05 LDU box tolerance
struct Vec {
    double x,y,z;
    Vec operator-(Vec b) const {return {x-b.x,y-b.y,z-b.z};}
    Vec operator+(Vec b) const {return {x+b.x,y+b.y,z+b.z};}
    Vec operator*(double a) const {return {x*a,y*a,z*a};}
    Vec cross(Vec b) const {return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
    double dot(Vec b) const {return x*b.x+y*b.y+z*b.z;}
    double length() const {return sqrt(dot(*this));}
    double operator[](int i) const {return i==0?x:i==1?y:z;}
};
struct Triangle {
    Vec v[3],e[3],n;
    double lo[3],hi[3];
    Triangle(const Vec* a) {
        for(int i=0;i<3;i++) {
            v[i]=a[i]; e[i]=a[(i+1)%3]-a[i];
            lo[i]=min({a[0][i],a[1][i],a[2][i]});
            hi[i]=max({a[0][i],a[1][i],a[2][i]});
        }
        n=e[0].cross(e[1]);
        n=n*(1/max(1.e-10,n.length()));
    }
    bool clip(const Triangle& b,Vec line,double &u,double& w,Vec &start) const {
        double d[3];
        for(int i=0;i<3;i++) d[i]=(v[i]-b.v[0]).dot(b.n);
        if (*min_element(d,d+3)>-eps || *max_element(d,d+3)<eps) return false;
        u=1e30; w=-1e30;
        for(int i=0;i<3;i++) {
            int j=(i+1)%3;
            if ((d[i]<0)==(d[j]<0)) continue;
            Vec hit=v[i]+e[i]*(d[i]/(d[i]-d[j]));
            double s=hit.dot(line);
            if(s<u) {u=s; start=hit;}
            w=max(w,s);
        }
        return true;
    }
};
bool seated(Vec a,Vec b, const Vec* sockets,int count) {
    for(int k=0;k<count;k++) {
        auto inside=[&](Vec p) {
            auto delta=p-sockets[2*k],axis=sockets[2*k+1];
            double h=axis.dot(delta);
            return h>=-eps && h<=4+eps && (delta-axis*h).length()<=6+eps;
        };
        if(inside(a) && inside(b)) return true;
    }
    return false;
}
// Intersect the time intervals of overlap on the face normals and all
// edge cross-products. The moving triangle withdraws along d for t >= 0.
bool blocked(const Triangle& a,const Triangle& b,Vec d) {
    double enter=0,leave=1e30;
    auto overlap=[&](Vec axis) {
        double len=axis.length();
        if(len<1e-8) return true;
        double u[3],v[3];
        for(int k=0;k<3;k++) { u[k]=a.v[k].dot(axis); v[k]=b.v[k].dot(axis); }
        double low=*min_element(v,v+3)-*max_element(u,u+3)+eps*len;
        double high=*max_element(v,v+3)-*min_element(u,u+3)-eps*len;
        double s=d.dot(axis);
        if(abs(s)<1e-9*len) return low<0 && high>0;
        if(low>=high) return false;
        if(s<0) swap(low,high);
        enter=max(enter,low/s); leave=min(leave,high/s);
        return enter<leave;
    };
    if(a.n.cross(b.n).length()<1e-7) {
        // Parallel surfaces can pass through each other at a single instant.
        double speed=d.dot(a.n), gap=(b.v[0]-a.v[0]).dot(a.n);
        if(abs(speed)<1e-9 || gap/speed<=eps) return false;
        enter=leave=gap/speed;
        for(auto tri:{&a,&b}) for(auto edge:tri->e) {
            Vec axis=edge.cross(a.n);
            double la=1e30,ha=-1e30,lb=1e30,hb=-1e30;
            for(int k=0;k<3;k++) {
                double x=(a.v[k]+d*enter).dot(axis),y=b.v[k].dot(axis);
                la=min(la,x); ha=max(ha,x); lb=min(lb,y); hb=max(hb,y);
            }
            if(ha<=lb+eps*axis.length() || hb<=la+eps*axis.length()) return false;
        }
        return true;
    }
    if(!overlap(a.n) || !overlap(b.n)) return false;
    for(auto x:a.e) for(auto y:b.e) if(!overlap(x.cross(y))) return false;
    return true;
}
}
// 0 clear, 1 crossing restricted to a mated stud, 2 interference
static int inspect(const Vec* av,int m,const Vec* bv,int n,const Vec* seats,int count,const Vec* ray,const Vec* flex) {
    vector<Triangle> B;
    B.reserve(n);
    for(int k=0;k<n;k++) B.emplace_back(bv+3*k);
    int state=0;
    for(int i=0;i<m;i++) {
        Triangle a(av+3*i);
        for(auto &b:B) {
            bool away=false;
            for(int k=0;k<3;k++) {
                if(((!ray || (*ray)[k]>=-1e-9) && a.lo[k]>b.hi[k]) ||
                   ((!ray || (*ray)[k]<=1e-9) && a.hi[k]<b.lo[k])) {away=true;break;}
            }
            if(away) continue;
            if(ray) {
                if(blocked(a,b,*ray)) return 2;
                continue;
            }
            Vec line=a.n.cross(b.n);
            double len=line.length();
            if(len<1e-7) continue;
            line=line*(1/len);
            double u,v,w,x;
            Vec start,other;
            if(!a.clip(b,line,u,v,start) || !b.clip(a,line,w,x,other)) continue;
            if(min(v,x)-max(u,w)<eps) continue;
            Vec first=start+line*(max(u,w)-u),last=start+line*(min(v,x)-u);
            if(flex) {
                auto inside=[&](Vec p) {
                    Vec delta=p-flex[0], axis=flex[1];
                    double h=axis.dot(delta);
                    return abs(h)<=flex[2].x+eps && (delta-axis*h).length()<=flex[2].y+eps;
                };
                if(!inside(first) || !inside(last)) return 2;
            } else if(!seated(first,last,seats,count)) return 2;
            state=1;
        }
    }
    return state;
}

extern "C" int check(const Vec* a,int m,const Vec* b,int n,const Vec* seats,int count,const Vec* ray) {
    return inspect(a,m,b,n,seats,count,ray,nullptr);
}

// A measured connector may flex only within its own cylindrical envelope.
// Both ends of every crossing segment must lie inside this convex volume.
extern "C" int check_joint(const Vec* a,int m,const Vec* b,int n,const Vec* cylinder) {
    return inspect(a,m,b,n,nullptr,0,nullptr,cylinder);
}
