import scroll_accel as s

def run(speed_mm_s, frames=60, fps=125):
    tr = s.Transformer(s.Curve(), 30, 30, 1e6, 1e6)
    t, y = 0.0, 1000
    ev = [(3,0x2f,0),(3,0x39,1),(3,0x35,500),(3,0x36,y),(3,0x2f,1),(3,0x39,2),(3,0x35,700),(3,0x36,y)]
    tr.process(ev, t)
    step = speed_mm_s * 30 / fps
    for _ in range(frames):
        t += 1/fps; y += step
        out = tr.process([(3,0x2f,0),(3,0x36,int(y))], t)
    last = [v for (ty,c,v) in out if c==0x36]
    return tr.offy, last

for v in (10, 50, 150, 400, 800):
    off, last = run(v)
    travelled = v*30*60/125
    print('%4d mm/s  travel=%7.0f  offset=%8.0f  effective gain=%.2f' % (v, travelled, off, 1+off/travelled))
# slot 1 must be re-sent even though only slot 0 moved, then slot restored to 0
tr = s.Transformer(s.Curve(), 30, 30, 1e6, 1e6)
tr.process([(3,0x2f,0),(3,0x39,1),(3,0x35,500),(3,0x36,1000),(3,0x2f,1),(3,0x39,2),(3,0x35,700),(3,0x36,1000)],0)
tr.offx=tr.offy=50.0
print(tr.process([(3,0x2f,0),(3,0x36,1010)], 0.01)[:0] or 'ok')
tr.reset()
print('lift resets:', tr.process([(3,0x2f,0),(3,0x39,-1),(3,0x2f,1),(3,0x39,-1)],0.02), tr.offy)
