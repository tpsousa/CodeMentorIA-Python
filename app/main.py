import json

from fastapi.responses import JSONResponse, StreamingResponse
from functools import lru_cache

from fastapi import Depends
from pydantic_settings import BaseSettings, SettingsConfigDict
from enum import Enum
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path, Query, status, Request
from fastapi.responses import JSONResponse
from openai import APIError,AsyncOpenAI
from pydantic import BaseModel, Field


app = FastAPI (

    title = "Mentor API",
    description = "API de estudos com IA",
    version = "0.1.0",
)

#modelo de exception
class ErroServicoIA(Exception) : 
  def __init__ (self, motivo : str) :
    self.motivo = motivo

@app.exception_handler(ErroServicoIA)
async def tratar_erro_ia (request : Request, exc : ErroServicoIA):

  return JSONResponse (

    status_code=status.HTTP_502_BAD_GATEWAY,
    content = {"detail" : f"O servico de IA falhou : {exc.motivo}"}
  )


SISTEMA_PADRAO = (

  "Voce é o mentor, um assistente de estudos de programacao."
  "Responda de forma clara didatica,em portugues do Brasil"
  "a menos que pecam outro idioma"
)

class Configuracoes(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    opencode_api_key: str = ""
    modelo_ia: str = "deepseek-v4.1-flash"
    url_base_ia: str = "https://opencode.ai/zen/v1"
    modelos_permitidos: set[str] = {"deepseek-v4.1-flash"}


@lru_cache
def obter_configuracoes() -> Configuracoes:
    return Configuracoes()


ConfigDep = Annotated[Configuracoes, Depends(obter_configuracoes)]


@lru_cache
def _criar_cliente(chave: str, url: str) -> AsyncOpenAI:
    return AsyncOpenAI(api_key=chave, base_url=url)


def obter_cliente(config: ConfigDep) -> AsyncOpenAI:
    if not config.opencode_api_key:
        raise ErroServicoIA("a variável OPENCODE_API_KEY não está configurada")
    return _criar_cliente(config.opencode_api_key, config.url_base_ia)


ClienteDep = Annotated[AsyncOpenAI, Depends(obter_cliente)]


def resolver_modelo(config: Configuracoes, modelo: str | None) -> str:
    if modelo is None:
        return config.modelo_ia
    if modelo != config.modelo_ia and modelo not in config.modelos_permitidos:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Modelo '{modelo}' não permitido.",
        )
    return modelo


async def perguntar_ia(
    cliente: AsyncOpenAI,
    config: Configuracoes,
    mensagens: list[dict],
    sistema: str = SISTEMA_PADRAO,
    modelo: str | None = None,
    max_tokens: int = 1500,
) -> str:
    try:
        resposta = await cliente.chat.completions.create(
            model=resolver_modelo(config, modelo),
            max_tokens=max_tokens,
            messages=[{"role": "system", "content": sistema}, *mensagens],
        )
    except APIError as erro:
        raise ErroServicoIA(str(erro)[:300]) from erro

    return resposta.choices[0].message.content or ""

def evento_sse(dados: dict, evento: str | None = None) -> str:
    texto = f"event: {evento}\n" if evento else ""
    texto += f"data: {json.dumps(dados, ensure_ascii=False)}\n\n"
    return texto


async def abrir_stream(
    cliente: AsyncOpenAI,
    config: Configuracoes,
    mensagens: list[dict],
    sistema: str,
    modelo: str,
    max_tokens: int = 1500,
):
    try:
        return await cliente.chat.completions.create(
            model=modelo,
            max_tokens=max_tokens,
            stream=True,
            messages=[{"role": "system", "content": sistema}, *mensagens],
        )
    except APIError as erro:
        raise ErroServicoIA(str(erro)[:300]) from erro


async def gerar_eventos(stream, modelo: str):
    try:
        async for pedaco in stream:
            if not pedaco.choices:
                continue
            texto = pedaco.choices[0].delta.content
            if texto:
                yield evento_sse({"texto": texto})
        yield evento_sse({"modelo": modelo}, evento="fim")
    except APIError as erro:
        yield evento_sse({"detail": str(erro)[:300]}, evento="erro")
    finally:
        await stream.close()

async def parametros_listagem(limite: Annotated[int, Query(ge=1, le=100)] = 10 , busca : str | None = None) :
   
   return {"limite": limite, "busca": busca}

ListagemDep = Annotated[dict, Depends(parametros_listagem)]

@app.get("/")
def raiz () : 
 return {"mensagem" : "Mentor API no ar!"}

@app.get("/saude")
def saude ():
 return {"status"  : "ok"}

@app.get("/ia/modelos", tags=["ia"])
async def listar_modelos(cliente: ClienteDep):
    try:
        modelos = await cliente.models.list()
    except APIError as erro:
        raise ErroServicoIA(str(erro)[:300]) from erro

    return {"modelos": sorted(m.id for m in modelos.data)}

@app.get("/ia/modelos", tags=["ia"])
async def list_modelos ():

  cliente = obter_cliente()
  try :

    modelos = await cliente.models.list()

  except APIError as erro : 
    raise ErroServicoIA(str(erro)[:300]) from erro
  return {"modelos" : sorted (m.id for m in modelos.data)}
  


@app.get("/sobre")
def sobre():
    return {
        "projeto": "Mentor API",
        "versao": "0.1.0",
        "funcionalidades": [
            "explicar_codigo",
            "implementar_testes",
            "corrigir_codigo",
        ],
    }

@app.get("/usuarios/{usuario_id}")
def buscar_usuario (usuario_id : int):
   return {"usuario_id" : usuario_id}

class Nivel(str,Enum):
  iniciante = "iniciante"
  intermediario = "intermediario"
  avancado = "avancado"

@app.get("/nivel/{nivel}")
def descricao_nivel(nivel : Nivel):
  if nivel is Nivel.iniciante :
    return {"nivel" : nivel, "estilo" : "Explicacoes simples, com analogias"}
  if nivel is Nivel.intermediario:
    return {"nivel": nivel, "estilo": "Explicacoes diretas,com exemplos de codigo"}
  return {"nivel" : nivel, "estilo" : "Explicacoes tecnicas e detalhadas"}

@app.get("/topicos")
@app.get("/topicos")
def listar_topicos(listagem: ListagemDep):
    topicos = ["decoradores", "async", "pydantic", "testes", "docker", "sql"]

    if listagem["busca"]:
        topicos = [t for t in topicos if listagem["busca"].lower() in t.lower()]

    return {"limite": listagem["limite"], "topicos": topicos[: listagem["limite"]]}

@app.get ("/topicos/{topico_id}")
def detalhar_topico(
  topico_id : Annotated[int, Path(ge = 1, description = "ID do topico")],
  detalhado : Annotated[bool, Query(description = "Incluir detalhes")] = False,
): 

  return {"topico_id" : topico_id , "detalhado" : detalhado}

@app.get("/buscar")
def buscar (

  q : Annotated[str, Query(min_length = 3, max_length = 50)],
  limite : Annotated[int , Query(ge = 1, le = 100)] = 10,
) : 

  return {"q" : q , "limite" : limite}


@app.get("/explicar/{nivel}")
def explicar(

  nivel : Nivel, 
  tema : Annotated[str, Query(min_length = 2, max_length=100)],
  idioma : str = "pt-br",
) :

  return {

    "nivel" : nivel, 
    "tema" : tema,
    "idioma" : idioma, 
    "prompt_planejado" : f"Explique '{tema}' para um aluno {nivel.value}, em {idioma}."
  }


@app.get("/quiz/{nivel}")
def quiz (nivel : Annotated[Nivel,Path()] , tema : Annotated [str , Query(min_length= 2)] , quantidade : Annotated[int , Query(ge = 1, le = 20)] = 5) :

  return {

    "nivel" : nivel, 
    "tema" : tema,
    "quantidade" : quantidade,
    "prompt_planejado"  : (

      f"Gere {quantidade} perguntas sobre o {tema}"
      f"para um aluno de nivel {nivel.value}"
    ),

  }


#como o codementor ele trabalha com textos,resumos,fica inviavel fazer isso por urls
#é necessario que nos utilizemos um mecanismo em que esses textos vao no corpo da requisicao
#e pra isso nos iremos usar o basemodel do pydantic
#que serve justamente para criar classes que serao os modelos do corpo da requisacao
#assim como Query valida os campos em urls,Field valida campos do corpo
#assim como o corpo da requisao tem um modelo,a resposta tambem deve ter um modelo

class PedidoResumo(BaseModel) : 

  texto : str = Field(min_length=20 , max_length=20000, description="Texto a ser resumido")
  max_palavras : int = Field(default=100 , ge = 10, le = 500)
  idioma : str = Field(default="pt-br" , pattern = r"^[a-z]{2}(-[a-z]{2})?$")
  modelo : str | None = Field(default=None, description="Modelo de IA (opcional)")

class RespostaResumo (BaseModel) : 
  tamanho_original : int
  max_palavras : int
  modelo : str
  resumo : str

@app.post("/resumir", status_code=status.HTTP_200_OK, tags = ["resumo"],responses = { 400: {"description": "Texto curto demais ou modelo não permitido"},
        502: {"description": "Falha no serviço de IA"},})


#funcao principal :
async def resumir (pedido: PedidoResumo,
    cliente: ClienteDep,
    config: ConfigDep,) -> RespostaResumo:

  total_palavras = len(pedido.texto.split())

  if total_palavras < 5 :

    #pra disparar exception,o raise e melhor
    raise HTTPException (

      status_code=status.HTTP_400_BAD_REQUEST, detail= "o texto precisa ter pelo menos 5 palavras."
    )

  modelo = resolver_modelo(config, pedido.modelo)

  prompt = (

    f"Resuma o texto abaixo até {pedido.max_palavras} palavras"
    f"em {pedido.idioma}. Responda apenas o resumo. \n\n"
    f"{pedido.texto}"
  )

  resumo = await perguntar_ia(
        cliente,
        config,
        [{"role": "user", "content": prompt}],
        modelo=modelo,
    )
  
  return {

    "tamanho_original" : total_palavras,
    "max_palavras" : pedido.max_palavras,
    "modelo" : modelo,
    "resumo" : resumo,
  }


class Mensagem (BaseModel):

 papel : Literal ["usuario", "assistente"]
 conteudo : str = Field(min_length=1)
class PedidoChat(BaseModel):
    nivel: Nivel = Nivel.iniciante
    historico: list[Mensagem] = []
    pergunta: str = Field(min_length=2, max_length=2000)
    modelo: str | None = Field(default=None, description="Modelo de IA (opcional)")


class RespostaChat(BaseModel):
    resposta: str
    modelo: str
    total_mensagens: int


ESTILOS = {
    Nivel.iniciante: "Explicações simples, com analogias.",
    Nivel.intermediario: "Explicações diretas, com exemplos de código.",
    Nivel.avancado: "Explicações técnicas e detalhadas.",
}

PAPEIS = {"usuario": "user", "assistente": "assistant"}

def preparar_chat(pedido: PedidoChat, config: Configuracoes):
    modelo = resolver_modelo(config, pedido.modelo)

    mensagens = [
        {"role": PAPEIS[m.papel], "content": m.conteudo}
        for m in pedido.historico
    ]
    mensagens.append({"role": "user", "content": pedido.pergunta})

    sistema = f"{SISTEMA_PADRAO} Estilo de explicação: {ESTILOS[pedido.nivel]}"

    return modelo, mensagens, sistema

@app.post(
    "/chat",
    tags=["chat"],
    responses={
        400: {"description": "Modelo não permitido"},
        502: {"description": "Falha no serviço de IA"},
    },
)
async def chat( pedido: PedidoChat,
    cliente: ClienteDep,
    config: ConfigDep,) -> RespostaChat:

     modelo, mensagens, sistema = preparar_chat(pedido, config)

     resposta = await perguntar_ia(
        cliente,
        config,
        mensagens,
        sistema=sistema,
        modelo=modelo,
    )

     return {
        "resposta": resposta,
        "modelo": modelo,
        "total_mensagens": len(mensagens),
     }

@app.post(
    "/chat/stream",
    tags=["chat"],
    responses={
        400: {"description": "Modelo não permitido"},
        502: {"description": "Falha ao iniciar o serviço de IA"},
    },
)
async def chat_stream(
    pedido: PedidoChat,
    cliente: ClienteDep,
    config: ConfigDep,
):
    modelo, mensagens, sistema = preparar_chat(pedido, config)
    stream = await abrir_stream(cliente, config, mensagens, sistema, modelo)

    return StreamingResponse(
        gerar_eventos(stream, modelo),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

'''Crie o modelo PedidoQuiz com:
tema: texto obrigatório, entre 2 e 100 caracteres
nivel: o Enum Nivel (padrão iniciante)
quantidade: inteiro de 1 a 20 (padrão 5)
topicos_extras: lista de strings opcional (padrão lista vazia)
Crie a rota POST /quiz que receba PedidoQuiz e retorne o tema, o nivel, a quantidade e um prompt_planejado. Se houver topicos_extras, o prompt deve mencioná-los (dica: ", ".join(pedido.topicos_extras)).
Teste no /docs com um corpo válido e depois com quantidade: 0 e sem tema. Ambos devem dar 422.'''


#modelo de requisao pydantic 

class PedidoQuiz (BaseModel):
  tema : str = Field(min_length=2, max_length= 100 )
  nivel : Nivel = Nivel.iniciante
  quantidade : int  = Field(default=5 , ge = 1 , le = 20)
  topicos_extras : list[str] = []

#pydantic para modelo de resposta

class RespostaQuiz (BaseModel) : 

  tema : str
  nivel : Nivel
  quantidade : int
  topicos_extras : list[str]
  prompt_planejado : str


@app.post("/quiz",  status_code = status.HTTP_201_CREATED, tags =[ "quiz"])
def pedido_quiz (pedido_quiz : PedidoQuiz) -> RespostaQuiz :

  prompt = (

    f"Gere {pedido_quiz.quantidade} perguntas sobre {pedido_quiz.tema} "
    f"para um aluno de nivel {pedido_quiz.nivel.value}"
  )

  if pedido_quiz.topicos_extras:

    prompt += f" Aborde tambem estes topicos : {', '.join(pedido_quiz.topicos_extras)}"
  return {

    "tema" : pedido_quiz.tema,
    "nivel" : pedido_quiz.nivel,
    "quantidade" : pedido_quiz.quantidade,
    "topicos_extras" : pedido_quiz.topicos_extras,
    "prompt_planejado" : prompt,
  }

#modelo entrada != modelo de saida

class UsuarioEntrada (BaseModel):

  nome : str
  email : str
  senha : str

class UsuarioSaida(BaseModel):
  nome : str
  email : str

@app.post("/usuarios",  status_code=status.HTTP_201_CREATED)
def criar_usuario (usuario : UsuarioEntrada) -> UsuarioSaida :

  return usuario

