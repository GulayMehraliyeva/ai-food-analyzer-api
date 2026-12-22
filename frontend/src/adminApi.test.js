import { afterEach, describe, expect, it, vi } from 'vitest';
import { getAdminOverview, listAdminUsers, setAdminUserStatus, listMeals } from './api.js';

afterEach(() => vi.unstubAllGlobals());
function server(data, meta) {
  const fetcher = vi.fn(async () => new Response(JSON.stringify({success:true,data,meta}), {status:200}));
  vi.stubGlobal('fetch', fetcher);
  return fetcher;
}

describe('administration API client', () => {
  it('uses the JWT for the overview', async () => {
    const fetcher = server({accounts:2});
    expect(await getAdminOverview('admin-jwt')).toEqual({accounts:2});
    expect(fetcher).toHaveBeenCalledWith('/api/v1/admin/overview', expect.objectContaining({headers:{Authorization:'Bearer admin-jwt'}}));
  });
  it('encodes search, status and pagination', async () => {
    const fetcher = server([{id:'u'}], {total:1});
    expect(await listAdminUsers('admin-jwt',{page:2,perPage:10,search:'A+B & C',status:'suspended'})).toEqual({users:[{id:'u'}],meta:{total:1}});
    const path = fetcher.mock.calls[0][0];
    expect(Object.fromEntries(new URLSearchParams(path.split('?')[1]))).toEqual({page:'2',perPage:'10',search:'A+B & C',status:'suspended'});
  });
  it('sends a real boolean and an authenticated PATCH', async () => {
    const fetcher = server({isActive:false});
    expect(await setAdminUserStatus('admin-jwt','abc',false)).toEqual({isActive:false});
    expect(fetcher).toHaveBeenCalledWith('/api/v1/admin/users/abc/status',expect.objectContaining({method:'PATCH',body:'{"isActive":false}',headers:{Authorization:'Bearer admin-jwt','Content-Type':'application/json'}}));
  });
  it('preserves the selected owner in meal filtering', async () => {
    const fetcher=server([],{total:0});
    await listMeals('admin-jwt',{ownerId:'owner-id'});
    expect(new URLSearchParams(fetcher.mock.calls[0][0].split('?')[1]).get('ownerId')).toBe('owner-id');
  });
  it('surfaces forbidden responses instead of pretending success', async () => {
    vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({success:false,error:{code:'FORBIDDEN',message:'Administrator access required.'}}),{status:403})));
    await expect(getAdminOverview('user-jwt')).rejects.toMatchObject({status:403,code:'FORBIDDEN'});
  });
});
