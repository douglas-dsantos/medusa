from __future__ import annotations
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class MitochondrialState:
    healthy_pool: float
    damaged_pool: float
    fragmentation_proxy: float = 0.5

    def __post_init__(self):
        if not all(math.isfinite(v) and v>=0 for v in (self.healthy_pool,self.damaged_pool)):
            raise ValueError("mitochondrial pools must be finite and non-negative")
        if not 0<=self.fragmentation_proxy<=1: raise ValueError("fragmentation_proxy must be within [0,1]")

@dataclass(frozen=True)
class MitochondrialRates:
    biogenesis: float
    damage: float
    repair: float
    mitophagy: float
    fission: float
    fusion: float

    def __post_init__(self):
        if any(not math.isfinite(v) or v<0 for v in self.__dict__.values()): raise ValueError("rates must be finite and non-negative")


def _rhs(y, r):
    healthy, damaged, frag=y
    dh=r.biogenesis-r.damage*healthy+r.repair*damaged
    dd=r.damage*healthy-r.repair*damaged-r.mitophagy*damaged
    df=r.fission*(1-frag)-r.fusion*frag
    return dh,dd,df


def simulate(initial: MitochondrialState, rates: MitochondrialRates, duration: float, dt: float=0.01):
    if not math.isfinite(duration) or duration<=0 or not math.isfinite(dt) or dt<=0: raise ValueError("duration and dt must be positive")
    n=math.ceil(duration/dt); h=duration/n; y=[initial.healthy_pool,initial.damaged_pool,initial.fragmentation_proxy]; out=[]
    for i in range(n+1):
        out.append({"time":i*h,"healthy_pool":y[0],"damaged_pool":y[1],"total_pool":y[0]+y[1],"fragmentation_proxy":y[2]})
        if i==n: break
        k1=_rhs(y,rates)
        k2=_rhs([y[j]+h*k1[j]/2 for j in range(3)],rates)
        k3=_rhs([y[j]+h*k2[j]/2 for j in range(3)],rates)
        k4=_rhs([y[j]+h*k3[j] for j in range(3)],rates)
        y=[y[j]+h*(k1[j]+2*k2[j]+2*k3[j]+k4[j])/6 for j in range(3)]
        if min(y[0],y[1]) < -1e-8: raise ArithmeticError("integration produced a negative pool; reduce dt or inspect rates")
        y[0]=max(0.0,y[0]); y[1]=max(0.0,y[1]); y[2]=min(1.0,max(0.0,y[2]))
    return out


def pool_balance_note():
    return "fission/fusion remodel network topology but are not added as net mass sources; total pool changes through biogenesis, damage transfer, repair transfer and mitophagy removal"
