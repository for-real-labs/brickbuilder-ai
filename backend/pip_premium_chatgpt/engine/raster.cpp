// Orthographic and pinhole renderer. Object id is used only for the molded seam.
#include <cmath>
#include <vector>
#include <thread>
#include <algorithm>
#include <cstdint>
using namespace std;
struct V {
    float x,y,z;
    V operator+(V b)const{return{x+b.x,y+b.y,z+b.z};}
    V operator-(V b)const{return{x-b.x,y-b.y,z-b.z};}
    V operator*(float k)const{return{x*k,y*k,z*k};}
    float dot(V b)const{return x*b.x+y*b.y+z*b.z;}
    V cross(V b)const{return{y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
    V unit()const{return *this*(1.f/sqrtf(max(1.e-20f,dot(*this))));}
};
struct Pixel { float z; V n; int part,ink; };
struct Frame {
    int w,h;
    float scale, focal = 0, cx = 0, cy = 0;
    vector<Pixel> buf,window;
    static constexpr Pixel empty={-1.e15f,{0,0,0},0,0};
    Frame(int a,int b,float s):w(a),h(b),scale(s),buf(w*h,empty){}
    void triangle(V a,V b,V c,int id,int ink){
        // Preserve normals in 3D. Interpolate projected depth, which is
        // linear on the image plane, to resolve overlapping surfaces.
        V normal=(b-a).cross(c-a);
        if(focal>0) {
            auto project=[this](V p) {
                float f=focal/(focal-p.z);
                return V{cx+p.x*f,cy+p.y*f,p.z*f};
            };
            a=project(a); b=project(b); c=project(c);
        }
        V u=b-a, v=c-a, n=u.cross(v);
        if(fabs(n.z)<1.e-6f)return;
        int x0=max(0,(int)ceilf(min({a.x,b.x,c.x})));
        int x1=min(w-1,(int)floorf(max({a.x,b.x,c.x})));
        int y0=max(0,(int)ceilf(min({a.y,b.y,c.y})));
        int y1=min(h-1,(int)floorf(max({a.y,b.y,c.y})));
        if(x1<x0||y1<y0)return;
        // Keep the first clear surface and the first solid surface separately.
        // The back and front of a thick pane must not accumulate opacity.
        auto &surface=(ink&0x4000000)?window:buf;
        if(surface.empty())surface.resize(w*h,empty);
        float inv=1.f/n.z;
        n=normal.unit()*(normal.z<0?-1.f:1.f);
        for(int y=y0;y<=y1;y++){
            float t1=(y-a.y)*u.x, t2=(y-a.y)*v.x;
            for(int x=x0;x<=x1;x++){
                float s=((x-a.x)*v.y-t2)*inv;
                float t=(t1-(x-a.x)*u.y)*inv;
                if(s<-.00001f||t<-.00001f||s+t>1.00001f)continue;
                float z=a.z+u.z*s+v.z*t;
                auto &p=surface[y*w+x];
                if(z>p.z)p={z,n,id,ink};
            }
        }
    }
    void shade(unsigned char *out,int k,int nt){
        const V key=V{-.47f,-.78f,.56f}.unit(), fill=V{.92f,-.29f,.12f}.unit();
        const V halfvec=(key+V{0,0,1}).unit(),half2=(fill+V{0,0,1}).unit();
        const V strip=V{.24f,-.97f,.12f}.unit();
        float radius=clamp(16.f*scale,7.f,115.f);
        const int ns=32;
        int dx[ns],dy[ns];
        for(int s=0;s<ns;s++){
            float r=1.f+radius*powf((s+.4f)/ns,1.65f);
            dx[s]=roundf(cosf(s*2.39996f)*r);
            dy[s]=roundf(sinf(s*2.39996f)*r);
        }
        for(int y=k;y<h;y+=nt)for(int x=0;x<w;x++){
            int i=y*w+x;auto p=buf[i];auto n=p.n;auto o=out+4*i;
            if(!p.part){o[0]=o[1]=o[2]=o[3]=0;continue;}
            float occ=0, seam=0;
            for(int s=0;s<ns;s++){
                int xx=x+dx[s],yy=y+dy[s];
                if(xx<0||yy<0||xx>=w||yy>=h)continue;
                auto q=buf[yy*w+xx];
                if(!q.part)continue;
                V delta={(float)dx[s],(float)dy[s],q.z-p.z};
                float rr=delta.dot(delta);
                if(rr<radius*radius*2.f){
                    float a=n.dot(delta)/sqrtf(max(.001f,rr))-.046f;
                    occ+=max(0.f,a)*(1.f-rr/(radius*radius*2.f));
                }
                if(s<10&&p.part!=q.part&&fabs(delta.z)<radius*.6f)seam+=.078f;
            }
            float ao=clamp(1.f-occ*(1.68f/ns)-min(seam,.42f),.30f,1.f);
            float d=.625f+.40f*max(0.f,n.dot(key))+.19f*max(0.f,n.dot(fill))-.10f*n.y;
            bool metal=p.ink&0x1000000,glass=p.ink&0x2000000;
            float rim=powf(1.f-n.z,3.f);
            float shine=powf(max(0.f,n.dot(halfvec)),36.f)*40.f+
                        powf(max(0.f,n.dot(half2)),49.f)*34.f+
                        powf(max(0.f,n.dot(strip)),12.f)*11.f+rim*25.f;
            if(metal){d*=1.12f;shine=shine*1.7f+8.f+18.f*cosf(7.f*n.y);}
            if(glass){d*=1.09f;shine+=26.f*rim;}
            for(int c=0;c<3;c++){
                float ink=(p.ink>>(16-8*c))&255;
                float val=(ink*d+shine+3)*ao;
                if(val>235.f)val=235.f+(val-235.f)*.40f;
                o[c]=(unsigned char)clamp(val,0.f,255.f);
            }
            o[3]=255;
        }
        if(window.empty())return;
        for(int y=k;y<h;y+=nt)for(int x=0;x<w;x++){
            int i=y*w+x;
            const auto &p=window[i];
            if(!p.part||p.z<=buf[i].z)continue;
            auto o=out+4*i;
            auto n=p.n;
            // Reflection strengthens with grazing angle. Vary the studio
            // highlight across the pane while retaining the interior.
            float rim=powf(1.f-n.z,3.f);
            float sky=clamp(.52f-.5f*n.y+.46f*(.5f-y/float(h)),0.f,1.f);
            float gloss=powf(max(0.f,n.dot(halfvec)),48.f);
            float a=clamp(.19f+.19f*sky+.54f*rim+.32f*gloss,.16f,.92f);
            for(int c=0;c<3;c++){
                float tint=102.f+23.f*c+85.f*sky+78.f*gloss;
                // Smoke glass attenuates the cabin and the reflected sky.
                bool smoked=p.ink&0x8000000;
                float through=smoked ? .48f+((p.ink>>(16-8*c))&255)/360.f : 1.f;
                if(smoked)tint*=.82f;
                float val=o[3] ? (1.f-a)*o[c]*through+a*tint : tint;
                o[c]=(unsigned char)clamp(val,0.f,255.f);
            }
            if(!o[3])o[3]=(unsigned char)(255*a);
        }
    }
};
extern "C" {
Frame* frame_new(int w,int h,float scale){return new Frame(w,h,scale);}
void set_perspective(Frame* f,float focal,float cx,float cy){
    f->focal=focal; f->cx=cx; f->cy=cy;
}
void place(Frame *f,int n,const V* v,const int* colors,int id,int ink,const V *matrix,const V *origin){
    for(int i=0;i<n;i++){
        V tri[3];
        for(int j=0;j<3;j++){
            V a=v[3*i+j];
            tri[j]=*origin+V{matrix[0].dot(a),matrix[1].dot(a),matrix[2].dot(a)};
        }
        f->triangle(tri[0],tri[1],tri[2],id,colors[i]==-1?ink:colors[i]);
    }
}
void finish(Frame *f,unsigned char *out,int nt){
    vector<thread> pool;
    for(int i=0;i<nt;i++)pool.emplace_back(&Frame::shade,f,out,i,nt);
    for(auto &t:pool)t.join();
}
void frame_free(Frame *f){ delete f; }
}
