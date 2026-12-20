import os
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



URL_BASE_IA = "https://opencode.ai/zen/v1"

#cria uma variavel de ambiente que guarda o modelo padrao
MODELO_PADRAO = os.getenv("MODELO_AI", "deepseek-v4.1-flash")

MODELOS_PERMITIDOS = {

  "deepseek-v4.1-flash",

}

SISTEMA_PADRAO = (

  "Voce é o mentor, um assistente de estudos de programacao."
  "Responda de forma clara didatica,em portugues do Brasil"
  "a menos que pecam outro idioma"
)

def obter_cliente() -> AsyncOpenAI :
  chave = os.getenv("OPENCODE_API_KEY")
  if not chave : 
    raise ErroServicoIA("a variavel de OPENCODE_AI_KEY nao está configurada")
  return AsyncOpenAI (api_key = chave , base_url= URL_BASE_IA)

#verificar se está tudo certo com o modelo
#se n tiver modelo explicito,retorna o modelo padrao
#se n for o modelo padrao,verifica modelos permitidos
#se n cair em nenhum desses casos,dispara um http exception
def resolver_modelo(modelo : str | None) -> str :
  if modelo is None : 
    return MODELO_PADRAO

  if modelo != MODELO_PADRAO and modelo not in MODELOS_PERMITIDOS :

    raise HTTPException (
      status_code=status.HTTP_400_BAD_REQUEST,
      detail = f"Model '{modelo}' não permitido",
    )

  return modelo

async def perguntar_ia(

    mensagens : list[dict],
    sistema : str = SISTEMA_PADRAO,
    modelo : str | None = None,
    max_tokens : int = 1500,
) -> str:

  cliente = obter_cliente() 

  try :

    resposta = await cliente.chat.completions.create(

      model = resolver_modelo(modelo),
      max_tokens = max_tokens,
      messages = [{"role" : "system", "content" : sistema}, *mensagens]
    )

  except APIError as erro:

    raise ErroServicoIA(str(erro)[:300]) from erro
  return resposta.choices[0].message.content or ""


  
@app.get("/")
def raiz () : 
 return {"mensagem" : "Mentor API no ar!"}

@app.get("/saude")
def saude ():
 return {"status"  : "ok"}

@app.get("/ia", tags=["ia"])
def status_ia() :
  return {

    "chave_configurada": bool(os.getenv("OPENCODE_API_KEY")),
    "modelo_padrao" : MODELO_PADRAO,
    "modelos_permitidos" : sorted (MODELOS_PERMITIDOS)

  }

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
def listar_topicos(limite : int = 10 , busca : str | None = None):
  topicos = ["decoradores", "async", "pydantic", "testes", "docker", "sql", ]

  if busca :

    topicos = [t for t in topicos if busca.lower() in t.lower()]

  return {"limite" : limite, "topicos" : topicos[:limite]}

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
async def resumir (pedido : PedidoResumo) -> RespostaResumo:

  total_palavras = len(pedido.texto.split())

  if total_palavras < 5 :

    #pra disparar exception,o raise e melhor
    raise HTTPException (

      status_code=status.HTTP_400_BAD_REQUEST, detail= "o texto precisa ter pelo menos 5 palavras."
    )

  modelo = resolver_modelo(pedido.modelo)

  prompt = (

    f"Resuma o texto abaixo até {pedido.max_palavras} palavras"
    f"em {pedido.idioma}. Responda apenas o resumo. \n\n"
    f"{pedido.texto}"
  )

  resumo = await perguntar_ia (

    [{"role" : "user" , "content" : prompt}],
    modelo= modelo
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

class PedidoChat (BaseModel):
  nivel : Nivel = Nivel.iniciante
  historico : list[Mensagem] = []
  pergunta : str = Field(min_length= 2, max_length= 2000)

@app.post("/chat")
def chat (pedido : PedidoChat):

  return  {

    "total_mensagens" : len(pedido.historico) + 1,
    "nivel" : pedido.nivel, 
    "pergunta" : pedido.pergunta,

  }

@app.post("/explicar-codigo/{linguagem}")
def explicar_codigo(

  linguagem : str,
  pedido : PedidoResumo,
  detalhado : bool = False,
):

  return  {

    "linguagem" : linguagem, 
    "detalhado"  : detalhado,
    "pedido" : pedido,
  }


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

