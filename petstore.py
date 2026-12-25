from dataclasses import dataclass
from base64 import b64encode
from os import environ
from time import perf_counter
from uuid import uuid4

import requests
from pydantic import BaseModel

BASE_URL = environ.get("PETSTORE_URL", "https://petstore.swagger.io/v2")


class User(BaseModel):
    id: int
    username: str
    firstName: str = "QA"
    lastName: str = "Test"
    email: str = "qa@example.invalid"
    password: str = "DemoOnly!42"


class Order(BaseModel):
    id: int
    petId: int
    quantity: int = 1
    status: str = "placed"
    complete: bool = False


class Pet(BaseModel):
    id: int
    name: str
    photoUrls: list[str] = []
    status: str = "available"
    tags: list[dict] = []


@dataclass(frozen=True)
class Case:
    operation: str
    entity: str
    method: str
    path: str
    normal: bool
    statuses: tuple
    style: str = ""


class BaseRequest:
    def __init__(self, base_url=BASE_URL, browser_page=None):
        self.base_url = base_url.rstrip("/")
        self.browser_page = browser_page
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})

    def request(self, method, route, **kwargs):
        started = perf_counter()
        if self.browser_page is None:
            response = self.session.request(method, self.base_url + route, timeout=14, **kwargs)
        else:
            response = self._browser_request(method, route, **kwargs)
        response.qa_ms = round((perf_counter() - started) * 1000)
        return response

    def _browser_request(self, method, route, **kwargs):
        files = kwargs.get("files",{})
        arguments = {
            "url": self.base_url + route, "method": method,
            "headers": dict(kwargs.get("headers",{})), "query": kwargs.get("params"),
            "json": kwargs.get("json"), "data": kwargs.get("data"),
            "files": {key:[name,b64encode(content).decode("ascii"),mime] for key,(name,content,mime) in files.items()},
        }
        receipt = self.browser_page.evaluate("""async ({url,method,headers,query,json,data,files})=>{
            const target=new URL(url);
            for(const [key,val] of Object.entries(query ?? {})) target.searchParams.set(key,val);
            const init={method,headers:{Accept:'application/json',...headers},signal:AbortSignal.timeout(14000)};
            if(Object.keys(files).length) {
                const form=new FormData();
                for(const [key,[name,encoded,mime]] of Object.entries(files)) {
                    form.append(key,new Blob([Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))],{type:mime}),name);
                }
                for(const [key,val] of Object.entries(data ?? {})) form.append(key,val);
                init.body=form;
            } else if(json!==null) {
                init.headers['Content-Type']='application/json';
                init.body=JSON.stringify(json);
            } else if(data!==null) {
                init.body=typeof data==='string'?data:new URLSearchParams(data);
            }
            const result=await fetch(target,init);
            return {status:result.status,headers:Object.fromEntries(result.headers),body:await result.text()};
        }""", arguments)
        response=requests.Response()
        response.status_code=receipt["status"]
        response.headers.update(receipt["headers"])
        response.encoding="utf-8"
        response._content=receipt["body"].encode("utf-8")
        response.url=arguments["url"]
        return response

    def close(self):
        self.session.close()


OPERATIONS = [
    ("pet-create","pet","POST","/pet", "pet", (200,201), (400,405,415,422)),
    ("pet-replace","pet","PUT","/pet", "pet-patch", (200,), (400,404,405,415,422)),
    ("pet-status","pet","GET","/pet/findByStatus", "status", (200,), (400,422)),
    ("pet-tags","pet","GET","/pet/findByTags", "tags", (200,), (400,422)),
    ("pet-get","pet","GET","/pet/{pet_id}", "", (200,), (404,)),
    ("pet-form","pet","POST","/pet/{pet_id}", "form", (200,), (404,405)),
    ("pet-delete","pet","DELETE","/pet/{pet_id}", "", (200,204), (404,)),
    ("pet-image","pet","POST","/pet/{pet_id}/uploadImage", "image", (200,), (400,404,415,422)),
    ("store-inventory","store","GET","/store/inventory", "inventory", (200,), (406,)),
    ("store-create","store","POST","/store/order", "order", (200,201), (400,405,415,422)),
    ("store-get","store","GET","/store/order/{order_id}", "", (200,), (400,404)),
    ("store-delete","store","DELETE","/store/order/{order_id}", "", (200,204), (400,404)),
    ("user-create","user","POST","/user", "user", (200,201), (400,405,415,422)),
    ("user-array","user","POST","/user/createWithArray", "user-list", (200,201), (400,405,415,422)),
    ("user-list","user","POST","/user/createWithList", "user-list", (200,201), (400,405,415,422)),
    ("user-get","user","GET","/user/{username}", "", (200,), (404,)),
    ("user-replace","user","PUT","/user/{username}", "user-patch", (200,), (400,404,405,415,422)),
    ("user-delete","user","DELETE","/user/{username}", "", (200,204), (404,)),
    ("user-login","user","GET","/user/login", "login", (200,), (405,)),
    ("user-logout","user","GET","/user/logout", "logout", (200,204), (406,)),
]

def cases():
    return [
        Case(op,entity,"POST" if op=="user-login" and not normal else method,path,normal,positive if normal else negative,style)
        for op,entity,method,path,style,positive,negative in OPERATIONS
        for normal in (True,False)
    ]


def new_record():
    suffix = uuid4().hex[:12]
    return int(suffix,16), "qa_" + suffix


def request_plan(case, token, alias):
    pet = Pet(id=token, name=alias, tags=[{"id": token, "name": alias}])
    user = User(id=token, username=alias)
    order = Order(id=token, petId=token)
    route = case.path.format(pet_id=token, order_id=token, username=alias)
    style = case.style
    options = {}
    if not case.normal:
        if style in {"pet","pet-patch","user","user-list","user-patch","order"}:
            options = {"data": "{", "headers": {"Content-Type": "application/json"}}
        elif style == "status":
            options = {"params": {"status": "not-a-status"}}
        elif style == "tags":
            options = {"params": {"tags": ""}}
        elif style in {"inventory","logout"}:
            options = {"headers": {"Accept": "image/png"}}
        elif case.entity=="store":
            route = case.path.format(order_id=-1)
        elif style == "image":
            options = {"headers": {"Content-Type": "text/plain"}}
        return route, options

    if style in {"pet","pet-patch"}:
        options = {"json": pet.model_copy(update={"name": alias+"-updated"}).model_dump()} if style.endswith("-patch") else {"json": pet.model_dump()}
    elif style=="status":
        options = {"params":{"status":"available"}}
    elif style=="tags":
        options = {"params":{"tags":alias}}
    elif style=="form":
        options = {"data":{"name":alias+"-form","status":"pending"}}
    elif style=="image":
        from base64 import b64decode
        png = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWHQAAAAASUVORK5CYII=")
        options = {"files":{"file":("qa-pixel.png",png,"image/png")}, "data":{"additionalMetadata":"QA demo"}}
    elif style=="order":
        options = {"json":order.model_dump()}
    elif style in {"user","user-list","user-patch"}:
        payload = user.model_copy(update={"firstName":"Updated"}).model_dump() if style=="user-patch" else user.model_dump()
        options = {"json":[payload] if style=="user-list" else payload}
    elif style=="login":
        options = {"params":{"username":alias,"password":user.password}}
    return route, options


def prepare(api, case, token, alias):
    if not case.normal:
        return
    if case.operation in {"pet-replace","pet-get","pet-form","pet-delete","pet-image","pet-tags"}:
        response=api.request("POST","/pet",json=Pet(id=token,name=alias,tags=[{"id":token,"name":alias}]).model_dump())
        assert response.status_code in (200,201), f"Подготовка Pet: HTTP {response.status_code}"
    elif case.operation in {"store-get","store-delete"}:
        response=api.request("POST","/store/order",json=Order(id=token,petId=token).model_dump())
        assert response.status_code in (200,201), f"Подготовка Order: HTTP {response.status_code}"
    elif case.operation in {"user-get","user-replace","user-delete","user-login","user-logout"}:
        response=api.request("POST","/user",json=User(id=token,username=alias).model_dump())
        assert response.status_code in (200,201), f"Подготовка User: HTTP {response.status_code}"


def cleanup(api, case, token, alias):
    if not case.normal or case.operation in {"pet-status","store-inventory","user-logout"}:
        if case.normal and case.operation=="user-logout":
            api.request("DELETE",f"/user/{alias}")
        return
    if case.operation.endswith("-delete"):
        return
    route={"pet":f"/pet/{token}","store":f"/store/order/{token}","user":f"/user/{alias}"}[case.entity]
    api.request("DELETE",route)


def validate(case, response, token, alias):
    assert response.status_code in case.statuses, f"HTTP {response.status_code}, ожидалось {case.statuses}"
    if response.status_code==204:
        return
    if case.normal:
        assert "json" in response.headers.get("Content-Type","").lower()
        body=response.json()
        op=case.operation
        if op in {"pet-create","pet-replace","pet-get"}:
            assert Pet.model_validate(body).id == token
        elif op=="pet-status":
            assert isinstance(body, list)
            assert all(item.get("status")=="available" for item in body)
        elif op=="pet-tags":
            assert isinstance(body,list)
            assert any(item.get("id")==token for item in body)
        elif op in {"store-create","store-get"}:
            assert Order.model_validate(body).id == token
        elif op=="store-inventory":
            assert isinstance(body,dict) and all(type(value) is int and value>=0 for value in body.values())
        elif op=="user-get":
            assert User.model_validate(body).username==alias
        else:
            assert isinstance(body,(dict,str)) and bool(body)
