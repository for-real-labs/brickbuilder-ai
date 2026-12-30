// Independent open-edge triangle penetration test for the Engineer workshop.
// Exclude coplanar contact and edges terminating on the face (LDraw units).
#include <cmath>

namespace {
struct Vector {
    double x, y, z;
    Vector operator-(Vector b) const { return {x-b.x, y-b.y, z-b.z}; }
    Vector cross(Vector b) const { return {y*b.z-z*b.y, z*b.x-x*b.z, x*b.y-y*b.x}; }
    double dot(Vector b) const { return x*b.x+y*b.y+z*b.z; }
};
struct Face { Vector v[3]; };

bool pierces(const Face& a, const Face& b) {
    const auto e=b.v[1]-b.v[0], f=b.v[2]-b.v[0], normal=e.cross(f);
    const double tolerance=std::sqrt(normal.dot(normal))*.025;
    for (int i=0; i<3; ++i) {
        const auto p=a.v[i]-b.v[0], q=a.v[(i+1)%3]-b.v[0];
        const double d=p.dot(normal), r=q.dot(normal);
        if (!((d>tolerance && r < -tolerance) || (d < -tolerance && r>tolerance))) continue;
        const auto t=q-p, h=t.cross(f);
        const double det=e.dot(h), u=p.dot(h)/det, w=t.dot(p.cross(e))/det;
        if (u>.001 && w>.001 && u+w<.999) return true;
    }
    return false;
}
}

extern "C" int crossing(const Face* a, int na, const Face* b, int nb) {
    for (int i=0; i<na; ++i)
        for (int j=0; j<nb; ++j)
            if (pierces(a[i], b[j]) || pierces(b[j], a[i])) return 1;
    return 0;
}
