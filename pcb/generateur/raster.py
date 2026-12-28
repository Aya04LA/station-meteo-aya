import struct, numpy as np
def lire(p):
    b = open(p, "rb").read(); n = struct.unpack("<I", b[80:84])[0]
    a = np.frombuffer(b[84:84+50*n], dtype=np.dtype([("n","<3f4"),("v","<9f4"),("a","<u2")]))
    return a["v"].reshape(-1,3,3).astype(float)
def rendre(tris_couleurs, taille=700, elev=28, azim=-55, fond=(1,1,1)):
    """tris_couleurs: liste de (triangles Nx3x3, rgb). Retourne image HxWx3 (z-buffer, ombrage plat + contours)."""
    e, a = np.radians(elev), np.radians(azim)
    # camera : regarde vers -dir
    d = np.array([np.cos(e)*np.cos(a), np.cos(e)*np.sin(a), np.sin(e)])
    droite = np.cross([0,0,1], d); droite /= np.linalg.norm(droite); haut = np.cross(d, droite)
    T = np.concatenate([t for t,_ in tris_couleurs]); C = np.concatenate([np.tile(c,(len(t),1)) for t,c in tris_couleurs])
    P = T.reshape(-1,3); ce = (P.min(0)+P.max(0))/2
    X = (T-ce)@droite; Y = (T-ce)@haut; Z = (T-ce)@d   # Z grand = proche
    ech = 0.9*taille/max(np.ptp(X), np.ptp(Y))
    sx = X*ech + taille/2; sy = taille/2 - Y*ech
    n = np.cross(T[:,1]-T[:,0], T[:,2]-T[:,0]); n /= np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-12)
    lum = np.array([0.35,-0.55,0.75]); lum /= np.linalg.norm(lum)
    ombre = 0.38 + 0.47*np.abs(n@lum) + 0.15*np.abs(n@d)
    col = np.clip(C*ombre[:,None],0,1)
    img = np.ones((taille,taille,3))*np.array(fond); zb = np.full((taille,taille), -1e18); idb = np.full((taille,taille), -1)
    for i in range(len(T)):
        x, y, z = sx[i], sy[i], Z[i]
        x0, x1 = int(max(np.floor(x.min()),0)), int(min(np.ceil(x.max()),taille-1))
        y0, y1 = int(max(np.floor(y.min()),0)), int(min(np.ceil(y.max()),taille-1))
        if x1 < x0 or y1 < y0: continue
        den = (y[1]-y[2])*(x[0]-x[2]) + (x[2]-x[1])*(y[0]-y[2])
        if abs(den) < 1e-12: continue
        gx, gy = np.meshgrid(np.arange(x0,x1+1)+0.5, np.arange(y0,y1+1)+0.5)
        w0 = ((y[1]-y[2])*(gx-x[2]) + (x[2]-x[1])*(gy-y[2]))/den
        w1 = ((y[2]-y[0])*(gx-x[2]) + (x[0]-x[2])*(gy-y[2]))/den
        w2 = 1-w0-w1
        m = (w0>=-1e-6)&(w1>=-1e-6)&(w2>=-1e-6)
        if not m.any(): continue
        zz = w0*z[0]+w1*z[1]+w2*z[2]
        sub = zb[y0:y1+1, x0:x1+1]; ok = m & (zz > sub)
        sub[ok] = zz[ok]; img[y0:y1+1, x0:x1+1][ok] = col[i]; idb[y0:y1+1, x0:x1+1][ok] = i
    # contours : discontinuites de profondeur ou de normale
    nz = np.where(idb>=0, 1, 0)
    nn = np.zeros((taille,taille,3)); v = idb>=0; nn[v] = n[idb[v]]
    bord = np.zeros((taille,taille), bool)
    for dy, dx in ((0,1),(1,0)):
        a1 = nn[:taille-dy, :taille-dx]; a2 = nn[dy:, dx:]
        deux = (nz[:taille-dy,:taille-dx]==1) & (nz[dy:,dx:]==1)
        diff = ((np.abs((a1*a2).sum(-1)) < 0.85) & deux) | (nz[:taille-dy,:taille-dx] != nz[dy:,dx:])
        z1 = zb[:taille-dy,:taille-dx]; z2 = zb[dy:,dx:]
        diff |= (np.abs(z1-z2) > 3*ech/ech*2) & (nz[:taille-dy,:taille-dx]==1) & (nz[dy:,dx:]==1)
        bord[:taille-dy,:taille-dx] |= diff
    img[bord] = np.minimum(img[bord], 0.25)
    return img
