# 左右に並んだ 2 枚のベタ（すき間 0.1 mm、クリアランス 0.2 mm）を、塗った形のまま DRC にかける。
# まっすぐ向き合ったすき間は、塗りの箱どうしが触れないので見逃されていた（パッチ 0119）。並びを入れ替えて 2 通り
# 使い方: kicad-python zone_gap.py 出力フォルダー  → 両方とも 1 件出れば終了コード 0
import pcbnew,sys,json,subprocess,os
def make(path,order):
    b=pcbnew.CreateEmptyBoard(); mm=pcbnew.FromMM
    def rect(x0,x1):
        c=pcbnew.SHAPE_LINE_CHAIN()
        for x,y in ((x0,0),(x1,0),(x1,10),(x0,10)): c.Append(mm(x),mm(y))
        c.SetClosed(True); return c
    nets=[]
    for n in ("A","B"):
        i=pcbnew.NETINFO_ITEM(b,n); b.Add(i); nets.append(i)
    e=pcbnew.PCB_SHAPE(b,pcbnew.SHAPE_T_RECT); e.SetStart(pcbnew.VECTOR2I(mm(-5),mm(-5))); e.SetEnd(pcbnew.VECTOR2I(mm(30),mm(15))); e.SetLayer(pcbnew.Edge_Cuts); b.Add(e)
    parts=[((0,10),nets[0]),((10.1,20),nets[1])]
    for (x0,x1),n in (parts if order else parts[::-1]):
        z=pcbnew.ZONE(b); z.SetLayer(pcbnew.F_Cu); z.SetNet(n); z.AddPolygon(rect(x0,x1)); z.SetLocalClearance(mm(0.2))
        p=pcbnew.SHAPE_POLY_SET(); p.AddOutline(rect(x0,x1)); z.SetFilledPolysList(pcbnew.F_Cu,p); z.SetIsFilled(True); b.Add(z)
    pcbnew.SaveBoard(path,b)
bad=0
for o in (0,1):
    f=os.path.join(sys.argv[1],"zone_gap%d.kicad_pcb"%o); make(f,o)
    subprocess.run(["kicad-cli-plus","pcb","drc","--format","json","-o",f+".json",f],capture_output=True)
    n=sum(v["type"]=="clearance" for v in json.load(open(f+".json"))["violations"])
    print("並び %d: すき間の違反 %d 件（1 件のはず）"%(o,n)); bad+=n!=1
sys.exit(bad!=0)
