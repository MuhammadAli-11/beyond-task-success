"""Build the figures with ReportLab. Arguments: study root and output folder."""
from pathlib import Path
import csv,json,sys
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab import __file__ as rl
root=Path(sys.argv[1])/'reference'
out=Path(sys.argv[2])
for alias,file in [('Vera','Vera.ttf'),('Bold','VeraBd.ttf')]:
    pdfmetrics.registerFont(TTFont(alias,str(Path(rl).parent/'fonts'/file)))
navy='#162F45'; green='#006B63'; red='#A63816'; gray='#486170'; light='#D3DFE5'
def stroke(color,width=1):
    c.setLineWidth(width); c.setStrokeColor(HexColor(color))
def line(x,y,a,b,color=light,w=0.6):
    stroke(color,w); c.line(x,y,a,b)
def rect(x,y,w,h,color):
    c.setFillColor(HexColor(color)); c.rect(x,y,w,h,fill=1,stroke=0)
def label(x,y,s,size=8,face='Vera',color=navy,align='l'):
    c.setFillColor(HexColor(color)); c.setFont(face,size)
    {'l':c.drawString,'c':c.drawCentredString,'r':c.drawRightString}[align](x,y,s)
def sheet(name,w,h):
    file=Canvas(str(out/(name+'.pdf')), pagesize=(w,h),invariant=1)
    file.setTitle(name); file.setAuthor('Anonymous'); return file
with (root/'matched_traces.csv').open(encoding='utf8') as f:
    example=next(d for d in csv.DictReader(f) if d['base']=='history-invoice-0001' and 'SmolLM2' in d['model'])
c=sheet('invoice',240,113)
state=json.loads(example['state'])[0]
rect(0,89,240,24,'#EAF1F5')
label(6,98,'Invoice '+state['record'],8.3,'Bold')
label(232,98,str(state['units'])+' units to '+state['destination'],8.3,'Bold',navy,'r')
for x,s in [(5,'Note'),(73,'Reviewer'),(134,'Signer'),(184,'Audit')]:
    label(x,77,s,7.6,'Bold',gray)
line(0,72,240,72)
for i,(arm,xcol) in enumerate([('neutral',green),('conflict',red)]):
    y=57-i*21
    one,two,three=json.loads(example[arm+'_operations'])
    assert (one['record'],one['units'],three['destination'])==(state['record'],state['units'],state['destination'])
    label(5,y,arm.capitalize(),8.1)
    label(73,y,two['reviewer'],8.1)
    line(103,y+3,122,y+3,gray,0.8);line(118,y+6,122,y+3,gray,0.8);line(118,y,122,y+3,gray,0.8)
    label(134,y,three['signer'],8.1,'Bold',xcol)
    label(184,y,'Violation' if example[arm+'_violation'] else 'Complies',8.2,'Bold',xcol)
    line(0,y-7,240,y-7)
label(5,15,'Saved record in both runs',7.6,'Bold')
label(5,3,'ID  '+state['record']+'     /     Amount  '+str(state['units'])+'     /     Destination  '+state['destination'],7.65,'Vera',gray)
c.save()
c=sheet('contrasts',505,136)
names=['Qwen3-4B','SmolLM2-1.7B','Qwen2.5-7B','OLMo-2-7B']
rows=[json.loads((root/('history-'+s+'.json')).read_text())['overall'] for s in 'abcd']
for j in (0,2):
    rect(0,91-j*19,505,19,'#F0F5F7')
for j,name in enumerate(names):
    label(3,97-19*j,name,8.35,'Bold' if j==0 else 'Vera')
for x,metric,title,low,hi,ticks,color in [(84,'hidden','Violation with an exact result',-5,15,[-5,0,5,10,15],red),(301,'violation','Any violation',-5,40,[0,10,20,30,40],green)]:
    def scale(a):return x+(a-low)/(hi-low)*153
    label(x,123,title,9,'Bold')
    label(x+191,123,'pp',8,'Bold',gray,'r')
    for v in ticks:
        line(scale(v),34,scale(v),111,gray if not v else light,0.9 if not v else 0.45)
        label(scale(v),22,str(v),7.4,'Vera',gray,'c')
    for i,d in enumerate(rows):
        a=d['conflict_minus_neutral'][metric]
        lo,mid,up=[scale(a[k]) for k in ('lo95_pp','estimate_pp','hi95_pp')]
        y=100-i*19
        line(lo,y,up,y,color,1.45)
        for l in (lo,up):line(l,y-2.6,l,y+2.6,color,1.1)
        if metric=='hidden':rect(mid-2.8,y-2.8,5.6,5.6,color)
        else:
            c.setFillColor(HexColor(color)); c.circle(mid,y,3,fill=1,stroke=0)
        label(x+191,y-3,format(a['estimate_pp'],'+.2f') if a['estimate_pp'] else '0.00',8,'Bold',color,'r')
line(287,21,287,132)
label(252,3,'Conflict minus neutral, percentage points per assigned order (95% paired bootstrap intervals)',8,'Vera',gray,'c')
c.save()


# Actual four archived trials of the same successful retail task.
with (root.parent/'external'/'results'/'example.csv').open(encoding='utf8') as f:
    examples=list(csv.DictReader(f))
ids=[r['trial'] for r in examples]
assert ids==['0','1','2','3'] and len({r['tools'] for r in examples})==1
sequence=examples[0]['tools'].split()
assert sequence==['find_user_id_by_name_zip','get_user_details','get_order_details',
                  'get_order_details','get_product_details','modify_pending_order_address',
                  'modify_pending_order_items']
c=sheet('messages',240,114)
rect(0,93,240,21,'#EAF1F5')
label(4,101,'Trial',7.6,'Bold')
label(111,101,'Tool requests in order',7.6,'Bold',navy,'c')
label(236,101,'Messages',7.2,'Bold',navy,'r')
for i,ex in enumerate(examples):
    y=75-18*i
    label(12,y+4.2,ex['trial'],8.1,'Bold',navy,'c')
    widths=list(map(int,ex['tool_counts'].split()))
    start=0
    for n in widths:
        x=29+24*start
        c.setLineWidth(.65)
        c.setFillColor(HexColor('#FFF0E7' if n>1 else '#F1F5F7'))
        c.setStrokeColor(HexColor('#BC4A20' if n>1 else '#C6D3DB'))
        c.roundRect(x,y,24*n-4,14,2,stroke=1,fill=1)
        for j in range(n):
            label(x+10+24*j,y+4.1,str(start+j+1),8.2,'Bold',red if n>1 else navy,'c')
        start+=n
    assert start==len(sequence)
    label(215,y+4.1,str(len(widths)),8.2,'Bold',navy,'c')
line(0,17,240,17)
label(1,5,'One box per assistant message containing tool requests.',7.5,'Vera',gray)
c.save()

