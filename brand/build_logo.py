import cairosvg
HAND=open('hand.d').read()
DARK="#031718"; LINE="#06191A"; GOLD="#FCC34D"; TEAL="#58EDD4"; WHITE="#F7FAF9"
CX,CY=620,655
def svg(small=False, size=1254):
    p=[]
    vb = "48 83 1144 1144" if small else "0 0 1254 1254"
    p.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" width="{size}" height="{size}">')
    p.append('<title>HandDeck logo</title>')
    # ring: dark outline, gold band, dark disc
    p.append(f'<circle cx="{CX}" cy="{CY}" r="566" fill="{LINE}"/>')
    p.append(f'<circle cx="{CX}" cy="{CY}" r="556" fill="{GOLD}"/>')
    p.append(f'<circle cx="{CX}" cy="{CY}" r="520" fill="{LINE}"/>')
    p.append(f'<circle cx="{CX}" cy="{CY}" r="512" fill="{DARK}"/>')
    if not small:
        p.append(f'<path d="M628,20 L664,99 L738,135 L664,171 L628,250 L592,171 L518,135 L592,99 Z" fill="{GOLD}" stroke="{LINE}" stroke-width="20" stroke-linejoin="round" paint-order="stroke"/>')
    # visor (VR headset = the deck)
    vis=("M380,349 H860 Q878,349 892,361 L958,420 Q971,432 971,450 V720 Q971,738 958,750 L908,812 Q896,825 878,825 H778 "
         "C724,825 708,769 620,769 C532,769 516,825 462,825 H362 Q344,825 332,812 L282,750 Q269,738 269,720 V450 "
         "Q269,432 282,420 L348,361 Q362,349 380,349 Z")
    p.append(f'<path d="{vis}" fill="none" stroke="{TEAL}" stroke-width="44" stroke-linejoin="round"/>')
    # ear pieces
    p.append(f'<path d="M233,500 V706 H210 A38,38 0 0 1 172,668 V538 A38,38 0 0 1 210,500 Z" fill="{TEAL}"/>')
    p.append(f'<path d="M1007,500 V706 H1030 A38,38 0 0 0 1068,668 V538 A38,38 0 0 0 1030,500 Z" fill="{TEAL}"/>')
    # keys: 3 x 2, the pressed one gold
    for row,y in enumerate((426,590)):
        for col,x in enumerate((386,554,722)):
            c=GOLD if (row,col)==(1,2) else TEAL
            p.append(f'<rect x="{x}" y="{y}" width="134" height="132" rx="24" fill="{c}"/>')
    if not small:
        # HD, italic (same slant as the original): H white with a gold key as its bar, D teal
        sk='transform="translate(0,1075) skewX(-20.4) translate(0,-1075)"'
        p.append(f'<g {sk}>')
        p.append(f'<rect x="358" y="884" width="62" height="191" fill="{WHITE}"/>')
        p.append(f'<rect x="490" y="884" width="62" height="191" fill="{WHITE}"/>')
        p.append(f'<rect x="420" y="967" width="70" height="14" fill="{WHITE}"/>')
        p.append(f'<rect x="429" y="950" width="52" height="48" rx="9" fill="{GOLD}" stroke="{DARK}" stroke-width="5" paint-order="stroke"/>')
        p.append(f'<path d="M567,884 H680 Q740,884 740,944 V1015 Q740,1075 680,1075 H567 V1025 H670 Q690,1025 690,1005 V954 Q690,934 670,934 H567 Z" fill="{TEAL}"/>')
        p.append('</g>')
    # gloved hand pressing the gold key
    if not small: p.append(f'<path d="{HAND}" fill="{WHITE}" stroke="{LINE}" stroke-width="16" stroke-linejoin="round" paint-order="stroke" fill-rule="evenodd"/>')
    p.append('</svg>')
    return "\n".join(p)
import os
os.makedirs('out', exist_ok=True)
open('out/handdeck-logo.svg','w').write(svg())
open('out/handdeck-icon-small.svg','w').write(svg(True))
cairosvg.svg2pdf(bytestring=svg().encode(), write_to='out/handdeck-logo.pdf')
cairosvg.svg2pdf(bytestring=svg(True).encode(), write_to='out/handdeck-icon-small.pdf')
cairosvg.svg2png(bytestring=svg().encode(), write_to='logo_1254.png')
for n in (1024, 512, 256):
    cairosvg.svg2png(bytestring=svg(size=n).encode(), write_to='out/handdeck-logo-%d.png' % n)
for n in (16, 24, 32, 48):
    cairosvg.svg2png(bytestring=svg(True, size=n).encode(), write_to='ico_%d.png' % n)
for n in (64, 128, 256):
    cairosvg.svg2png(bytestring=svg(size=n).encode(), write_to='ico_%d.png' % n)
from PIL import Image
imgs=[Image.open('ico_%d.png' % n).convert('RGBA') for n in (256,128,64,48,32,24,16)]
imgs[0].save('out/handdeck.ico', sizes=[i.size for i in imgs], append_images=imgs[1:])
