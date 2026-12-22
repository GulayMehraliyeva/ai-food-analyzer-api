import {describe,it,expect,vi} from "vitest";
import {difference,goalValue,isApprox,period,percent,readInsights,sources} from "./insights.js";

const now=new Date(2026,0,2,15);
const meal=(id,day,ownerId="a",source="usda")=>({id,ownerId,status:source?"analyzed":"unknown",
  eatenAt:new Date(2026,0,day,12).toISOString(),ingredients:source?[{source}]:[]});
const read=(items,load=async(_,q)=>({meals:items.slice((q.page-1)*50,q.page*50),meta:{total:items.length,page:q.page}}))=>
  readInsights("test",7,undefined,load,now);

describe("saved meal insights",()=>{
  it("counts people, not uploads, and requires distinct days",async()=>{
    const s=await read([meal(1,1),meal(2,1),meal(3,2,"a","ai-estimate"),meal(4,2,"b"),meal(5,2,"c",null)]);
    expect(s).toMatchObject({accounts:2,repeat:1,analyzed:4,total:5,onlyUSDA:3,estimated:1,unknown:1});
    expect(s.days.slice(-2).map(d=>d.analyzed)).toEqual([2,2]);
  });
  it("includes the whole local date and crosses years",()=>{
    const p=period(7,now);
    expect(new Date(p.start).getDate()).toBe(27);
    expect(new Date(p.end).getDate()).toBe(3);
    expect(new Date(p.start).getHours()).toBe(0);
  });
  it("handles days with no saved data",async()=>{
    expect((await read([])).accounts).toBe(0);
    expect(percent(0,0)).toBe("—");
    expect(percent(0,3)).toBe("0%");
  });
  it("reads multiple pages",async()=>{
    expect((await read(Array.from({length:53},(_,i)=>meal(i,1)))).analyzed).toBe(53);
  });
  it("refuses misleading partial results",async()=>{
    await expect(read([meal(1,2),meal(1,2)])).rejects.toThrow(/changed/);
    await expect(read([],async()=>({meals:[],meta:{total:501}}))).rejects.toThrow(/500/);
  });
  it("does not load another page after leaving",async()=>{
    const load=vi.fn();
    await expect(readInsights("test",7,{aborted:true},load,now)).rejects.toThrow();
    expect(load).not.toHaveBeenCalled();
  });
  it("does not classify missing labels or mixed records as purely USDA",async()=>{
    const a=meal(1,1); a.ingredients.push({source:"ai-estimate"});
    expect(await read([a,meal(2,1,"a","legacy")])).toMatchObject({onlyUSDA:0,estimated:1});
  });
});
it("treats approximate matches as a subset",()=>{
  expect(sources([{source:"usda",matchScore:94},{source:"usda",matchScore:95},{source:"ai-estimate"},{}])).toEqual({usda:2,ai:1,other:1,approximate:1});
  expect(isApprox({source:"usda",matchScore:null})).toBe(false);
});
it("shows signed neutral deltas without floating point noise",()=>{
  expect(difference(130.8,155.8)).toBe("+25");
  expect(difference(3.2,3.1)).toBe("-0.1");
  expect(difference(7,7)).toBe("0");
});
it("accepts only positive whole goals in supported units",()=>{
  expect(goalValue("3","meals")).toBe(3);
  expect(goalValue(0,"calories")).toBeNull();
  expect(goalValue(2.5,"meals")).toBeNull();
  expect(goalValue(5,"unknown")).toBeNull();
});
