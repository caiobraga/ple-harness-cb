"""Independent design checks. Supply project criteria in consistent units.
Each numeric margin is negative on failure. These are screening checks only.
"""
from math import isfinite, floor

def _finite(*xs):
    if not all(isfinite(x) for x in xs):
        raise ValueError("missing or non-finite design input")

def platform(width, plank, permitted_gap, minimum, duty, rating, weight, factor):
    """All widths in one unit. Whole planks within uprights, uniform bearing.
    Check leg, deck, local loads, support and ties separately.
    """
    _finite(width, plank, permitted_gap, minimum, duty, rating, weight, factor)
    if min(width, plank, minimum, rating, factor)<=0 or min(permitted_gap,duty,weight)<0:
        raise ValueError("bad platform data")
    count=floor(width/plank)
    return count, dict(coverage=permitted_gap-(width-count*plank),
                       width=count*plank-minimum,
                       capacity=count*(rating-weight)-factor*duty)

def tie_levels(height, base, ratio, lift, spacing):
    """Regular frame elevations. First tie nearest trigger, then at most
    spacing apart until top is within ratio*base. Verify local rules first."""
    _finite(height, base, ratio, lift, spacing)
    if min(height,base,ratio,lift,spacing)<=0 or spacing<lift:
        raise ValueError("invalid frame spacing")
    limit=base*ratio
    if height<=limit:
        return []
    n=max(1,min(floor(height/lift),floor(limit/lift+0.5)))
    if n*lift>height:
        raise ValueError("no supported elevation")
    levels=[n*lift]
    while height-levels[-1]>limit:
        nxt=min(levels[-1]+floor(spacing/lift)*lift,floor(height/lift)*lift)
        if nxt<=levels[-1]:
            raise ValueError("cannot meet top restraint")
        levels.append(nxt)
    return levels

def pulls(length, stations, maximum, clearance, minimum=0):
    """Shortest sequence of intermediate structures by count along a route.
    Stations are cumulative distances across all methods. clearance(x) returns
    signed setback at a candidate location. Endpoints are checked separately.
    Returns None if infeasible. Also check bends, pulling forces and end limits.
    """
    _finite(length,maximum,minimum)
    if length<=0 or maximum<=0 or not 0<=minimum<=maximum:
        raise ValueError("invalid span bounds")
    nodes=[0]
    for x in sorted(set(stations)):
        _finite(x)
        if 0<x<length:
            d=clearance(x)
            _finite(d)
            if d>=0:nodes.append(x)
    best={0:(0,0,[])}
    for x in nodes[1:]+[length]:
        choices=[(n+1,max(peak,x-y),path+[x]) for y,(n,peak,path) in best.items()
                 if minimum<=x-y<=maximum]
        if choices:best[x]=min(choices)
    return best[length][2][:-1] if length in best else None

def phase_conflicts(lines, footprints, clearance=0):
    """Input (id, phase, geometry) rows with Shapely geometries in plan units.
    Use actual buffered envelopes. Check terminal proximity independently."""
    _finite(clearance)
    if clearance<0:raise ValueError("negative clearance")
    pads=list(footprints)
    issues=[]
    for name,p,line in lines:
        for key,q,pad in pads:
            if p==q:continue
            if line.is_empty or pad.is_empty or not line.is_valid or not pad.is_valid:
                raise ValueError("invalid geometry")
            if line.intersects(pad) or line.distance(pad)<clearance:issues.append((name,key))
    return issues

def coverage(required, rows):
    """Check (requirement, scope) pairs against documented register rows.
    Require document, clause, value and unit. Preserve clause suffixes."""
    pairs=set(required)
    seen=set()
    bad=[]
    for i,r in enumerate(rows,1):
        if any(r.get(k) is None or not str(r[k]).strip()
               for k in ('requirement','scope','document','clause','value','unit')):
            bad.append(i)
        else:seen.add((r['requirement'],r['scope']))
    return dict(missing=sorted(pairs-seen),incomplete_rows=bad)

def bore_price(length, rate, depth, trigger, surcharge, fixed, minimum):
    """Footage-only surcharge above a depth trigger, then minimum per bore."""
    args=(length, rate, depth, trigger, surcharge, fixed, minimum)
    _finite(*args)
    if min(args)<0 or not length:raise ValueError("invalid price input")
    return max(minimum,fixed+length*rate*(1+surcharge*(depth>trigger)))

def sensitivity(recalculate, inputs, perturbations):
    """Check a real recalculation callback returning a mapping of output totals.
    perturbations maps input to (delta, outputs expected to change). A cached
    spreadsheet read alone is not recalculation."""
    base=recalculate(dict(inputs))
    stale=[]
    for k,(delta,keys) in perturbations.items():
        _finite(inputs[k],delta)
        if not delta:raise ValueError("zero perturbation")
        trial=recalculate({**inputs,k:inputs[k]+delta})
        for out in keys:
            _finite(base[out],trial[out])
            if trial[out]==base[out]:stale.append((k,out))
    return stale
