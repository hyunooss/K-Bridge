"""Local same-origin gateway, equivalent routes to deployment nginx."""
import os, sys
from pathlib import Path
import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, Response
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env')
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
TARGETS={'api':os.getenv('JAVA_BASE_URL','http://127.0.0.1:8081'),'rag':os.getenv('RAG_BASE_URL','http://127.0.0.1:8011'),'voice':os.getenv('VOICE_BASE_URL','http://127.0.0.1:8009')}

@app.api_route('/{path:path}',methods=['GET','POST','PUT','DELETE','OPTIONS','HEAD'])
async def route(path:str,request:Request):
    origin=request.headers.get('origin')
    allowed={'http://localhost:5184','http://127.0.0.1:5184'}
    if request.method not in ('GET','HEAD','OPTIONS') and origin and origin not in allowed:
        raise HTTPException(403,'Origin not allowed.')
    prefix=path.split('/')[0]
    if prefix in TARGETS:
        parts=[];size=0
        async for chunk in request.stream():
            size+=len(chunk)
            if size>9_000_000:raise HTTPException(413,'Request too large.')
            parts.append(chunk)
        upstream='/'+path if prefix=='api' else '/'+path[len(prefix)+1:]
        query=request.url.query
        url=TARGETS[prefix]+upstream+('?' + query if query else '')
        headers={k:v for k,v in request.headers.items() if k.lower() not in ['host','connection','content-length','accept-encoding']}
        try:
            async with httpx.AsyncClient(timeout=150,follow_redirects=False) as client:
                res=await client.request(request.method,url,headers=headers,content=b''.join(parts))
        except httpx.HTTPError:raise HTTPException(503,'Service unavailable. Please retry.') from None
        result=Response(res.content,status_code=res.status_code)
        result.raw_headers=[(k,v) for k,v in res.headers.raw if k.lower() not in [b'transfer-encoding',b'connection',b'content-encoding',b'content-length']]
        result.headers['content-length']=str(len(res.content));result.headers['cache-control']='no-store'
        return result
    if request.method not in ('GET','HEAD'):raise HTTPException(405)
    base=(ROOT/'frontend').resolve();target=(base/(path or 'index.html')).resolve()
    if not target.is_relative_to(base) or not target.is_file() or target.name.startswith('.'):
        raise HTTPException(404)
    if target.suffix not in ['.html','.js','.css','.woff2','.svg','.png','.ico']:raise HTTPException(404)
    return FileResponse(target,headers={'X-Content-Type-Options':'nosniff','Referrer-Policy':'same-origin','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'"})
