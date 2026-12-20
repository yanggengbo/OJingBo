# SPDX-License-Identifier: MPL-2.0
"""One immutable creative recipe, shared by previews and exports."""

from dataclasses import dataclass, fields
from math import cos, sin, pi

STYLES = ("原画增强", "高级 3D 动画", "电影级 CG")
# label, main control, optional parameters and their default levels
GROUPS = (
    ("电影调色", "grade", (("contrast", "对比度", 45), ("sat", "饱和度", 52))),
    ("HDR 风格 · SDR", "hdr", (("lights", "高光保护", 60), ("shade", "提亮阴影", 45))),
    (
        "柔光 Bloom",
        "bloom",
        (("radius", "扩散范围", 38), ("threshold", "亮度阈值", 78)),
    ),
    (
        "材质细节",
        "texture",
        (("micro", "纹理", 55), ("local", "局部对比", 40), ("sharp", "锐度", 32)),
    ),
    ("冷暖色温", "temp", (("tint", "色调", 50),)),
    (
        "胶片质感",
        "film",
        (("grain", "颗粒", 32), ("vignette", "暗角", 45), ("fade", "褪色", 15)),
    ),
    ("AI 景深", "depth", (("guard", "边缘保护", 65), ("focus", "焦点远近", 50))),
)
PRESETS = {
    "自然质感": (10, 14, 0, 26, 0, 0, 0),
    "无附加滤镜": (0, 0, 0, 0, 0, 0, 0),
    "暖色电影": (43, 25, 24, 14, 28, 32, 0),
    "清冷月光": (24, 28, 30, 20, -28, 8, 0),
    "柔光人像": (15, 15, 40, 6, 9, 0, 0),
    "金属高光": (16, 35, 16, 43, -10, 0, 0),
}


@dataclass(frozen=True)
class Look:
    style: int = 1
    power: int = 60
    grade: int = 10
    hdr: int = 14
    bloom: int = 0
    texture: int = 26
    temp: int = 0
    film: int = 0
    depth: int = 0
    contrast: int = 45
    sat: int = 52
    lights: int = 60
    shade: int = 45
    radius: int = 38
    threshold: int = 78
    micro: int = 55
    local: int = 40
    sharp: int = 32
    tint: int = 50
    grain: int = 32
    vignette: int = 45
    fade: int = 15
    guard: int = 65
    focus: int = 50

    def __post_init__(self):
        for f in fields(self):
            v = getattr(self, f.name)
            if type(v) is not int or not (-100 if f.name == "temp" else 0) <= v <= (
                2 if f.name == "style" else 100
            ):
                raise ValueError("参数超出范围 " + f.name)

    @classmethod
    def preset(cls, name, style=1, power=60):
        return cls(
            style=style,
            power=power,
            **{g[1]: v for g, v in zip(GROUPS, PRESETS[name], strict=True)},
        )

    def shader(self):
        """mpv MAIN operates on normalized RGB before the final YUV conversion."""
        s = self.style
        a = self.power / 100
        t = self.texture / 100
        fine = [0.105, 0.22, 0.16][s] * a + t * (
            0.004 * self.micro + 0.003 * self.sharp
        )
        wide = [0.02, 0.17, 0.23][s] * a + t * 0.005 * self.local
        form = [0.0, 0.32, 0.24][s] * a + t * 0.002 * self.local
        cg = (s == 2) * a
        volume = (s == 1) * a
        sat = (s == 1) * a * 0.082 - cg * 0.105 + self.grade * 0.00006 * (self.sat - 35)
        contrast = (
            cg * 0.39 + volume * 0.14 + self.grade * 0.00005 * (self.contrast - 26)
        )
        hdr = self.hdr * 0.01
        temp = self.temp * 0.01
        film = self.film * 0.01
        gl = """//!HOOK MAIN
//!BIND HOOKED
//!DESC OJingBo guarded texture and light
float yxY(vec3 p){return dot(p,vec3(.2126,.7152,.0722));}
vec4 hook(){
    vec4 base=HOOKED_tex(HOOKED_pos);
    vec3 c=base.rgb;
    float l=yxY(c), nearY=0., farY=0., lo=l, hi=l;
    for(int i=0;i<4;i++){
        vec2 d=vec2(i==0?1.:i==1?-1.:0.,i==2?1.:i==3?-1.:0.);
        float n=yxY(HOOKED_tex(HOOKED_pos+HOOKED_pt*d).rgb);
        nearY+=.25*n;
        farY+=.25*yxY(HOOKED_tex(HOOKED_pos+HOOKED_pt*d*2.7).rgb);
        lo=min(lo,n);hi=max(hi,n);
    }
    // Mid-scale light shaping with range weights. Avoid dragging bright borders across dark fabric.
    vec2 span=HOOKED_pt*clamp(HOOKED_size.y/225.,2.,12.);
    float sum=0., weight=0.;
    for(int j=0;j<8;j++){
        float angle=.78539816*float(j);
        float other=yxY(HOOKED_tex(HOOKED_pos+span*vec2(cos(angle),sin(angle))).rgb);
        float diff=l-other;
        float k=1.-smoothstep(.09,.24,abs(diff));
        sum+=k*diff;
        weight+=k;
    }
    float relief=clamp(sum/(weight+1.),-.085,.085)*smoothstep(.023,.12,l)*(1.-smoothstep(.76,1.,l));
    float protect=smoothstep(.012,.064,hi-lo)*(1.-smoothstep(.22,.53,hi-lo))
       *smoothstep(.015,.14,l)*(1.-smoothstep(.79,.99,l));
"""
        gl += f"""
    float detail=((l-nearY)*{fine:.6f}+(l-farY)*{wide:.6f})*protect;
    c+=clamp(detail,max(lo-l-.009,-.03),min(hi-l+.009,.03));
    c+=relief*{form:.6f};
    l=yxY(c);
    c+=l*(1.-l)*(smoothstep(.1,.85,l)*{volume * 0.19:.5f}+{cg:.5f}*vec3(.206,.118,.045));

    c+=l*(1.-l)*((l-.5)*{contrast:.6f}+ (1.-l)*{0.006 * hdr * self.shade:.6f}-l*{0.005 * hdr * self.lights:.6f});
    c+=(c-vec3(yxY(c)))*{sat:.6f};
    c+=l*(1.-l)*(vec3(.18,{(0.5 - self.tint / 100) * 0.24:.6f},-.23)*({temp:.6f})+
        vec3(.27,.06,-.31)*(l-.46)*{cg + self.grade * 0.009:.6f});
"""
        if self.bloom:
            gl += "vec3 glow=vec3(0.);\n"
            for i in range(24):
                r = (1.4 + self.radius * 0.18) * ((i + 1) / 24) ** 0.67
                x, y = cos(i * pi * 0.764) * r, sin(i * pi * 0.764) * r
                gl += f"{{vec3 b=HOOKED_tex(HOOKED_pos+HOOKED_pt*vec2({x:.5f},{y:.5f})).rgb;glow+=b*b*smoothstep({0.009 * self.threshold:.5f},{0.009 * self.threshold + 0.12:.5f},yxY(b));}}\n"
            gl += f"c+=(1.-c)*glow*{self.bloom * 0.006 / 24:.8f};\n"
        if film:
            gl += f"""
    vec2 d=HOOKED_pos-.5;
    float seed=fract(52.982*fract(dot(floor(HOOKED_pos/HOOKED_pt),vec2(.06711056,.00583715))));
    c=mix(c,vec3(.42),{film * self.fade * 0.0025:.6f});
    c*=1.-dot(d,d)*{film * self.vignette * 0.009:.6f};
    c+=(seed-.5)*{film * self.grain * 0.0009:.6f};
"""
        return gl + "return vec4(clamp(c,0.,1.),base.a);\n}\n"
