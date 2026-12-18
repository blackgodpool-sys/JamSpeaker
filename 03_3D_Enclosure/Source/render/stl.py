import FreeCAD as App, MeshPart
from FreeCAD import Matrix, Placement
R=r"C:/Users/SOMDUI/AppData/Local/Temp/claude/D--BLE-JoyController-Internship/f3a84e42-818c-42a1-aeec-cd439e395b4b/scratchpad/render/"
b=App.openDocument("D:/MODEL_CAD/Body.FCStd").getObject("Body").Shape
k=App.openDocument("D:/MODEL_CAD/back.FCStd").getObject("Body").Shape.copy()
k.Placement=Placement(Matrix(-1,0,0,200, 0,0,1,-5, 0,1,0,0, 0,0,0,1)).multiply(k.Placement)
for n,s in (("body",b),("back",k)):
    m=MeshPart.meshFromShape(Shape=s,LinearDeflection=0.05,AngularDeflection=0.15,Relative=False)
    m.write(R+n+".stl"); print(n,m.CountFacets)
