# Analisador de Disco

🇺🇸 [Read in English](README.md)

Uma ferramenta de desktop para Windows, feita em Python com Tkinter, que ajuda a entender o que está acontecendo com seus discos. Ela verifica o espaço livre, encontra arquivos grandes, lê a saúde real de HDs e SSDs pelos dados SMART, estima se o disco é novo ou usado, aponta sinais de disco falsificado e executa um teste de capacidade no estilo H2testw.

A interface do programa é em português (Brasil).

## Funcionalidades

### 1. Análise de espaço
- Escolha qualquer disco ou pasta e veja o tamanho total do conteúdo.
- Lista todos os arquivos maiores que **100 MB**, do maior para o menor.
- Mostra espaço total, usado e livre em GB, com uma situação simples:
  - mais de 20% livre: espaço confortável
  - de 10% a 20% livre: espaço ficando curto
  - menos de 10% livre: espaço quase cheio

> Espaço livre **não** é o mesmo que saúde do disco. Para saber a saúde, use o botão de SMART.

### 2. Saúde do disco (SMART)
- Detecta os discos físicos usando o [smartmontools](https://www.smartmontools.org/) (`smartctl`), incluindo HDs SATA, SSDs SATA e SSDs NVMe.
- Informa modelo, número de série, firmware, tipo, capacidade e temperatura.
- Veredito de saúde: **saudável**, **alerta** ou **crítica**, com base em:
  - resultado geral do SMART;
  - setores realocados, pendentes e incorrigíveis (atributos 5, 197 e 198);
  - atributos abaixo do limite de falha;
  - em NVMe: desgaste (percentual usado), reserva de blocos, aviso crítico e erros de mídia.
- Horas de uso e ciclos de energia, com classificação **novo / seminovo / usado / muito usado**.
- Verificação de autenticidade: procura incoerências comuns em discos falsificados ou adulterados (modelo genérico, série ausente, contadores zerados, ciclos demais para poucas horas, adaptadores USB escondendo o SMART etc.).
- **Modo simples:** se o smartmontools não estiver instalado, o programa oferece instalá-lo automaticamente pelo `winget`. Se você recusar, ele usa o próprio Windows (`Get-PhysicalDisk`), mostrando saúde, horas, temperatura e desgaste quando disponíveis, mas sem a verificação de autenticidade.

### 3. Teste de capacidade (estilo H2testw)
- Grava dados de teste no espaço livre do disco ou pasta escolhida, lê tudo de volta e compara.
- Tamanhos de teste: 1 GB, 2 GB, 4 GB, 8 GB ou todo o espaço livre.
- Detecta capacidade falsa (os dados "dão a volta" e sobrescrevem os anteriores), dados corrompidos e erros de gravação ou leitura.
- Mostra velocidade de escrita e de leitura, com barra de progresso e botão **Cancelar**.
- Os arquivos de teste são apagados ao final ou ao cancelar.
- A opção "Todo o espaço livre" é bloqueada no disco do Windows, por segurança.

## Requisitos

- Windows 10 ou 11
- Python 3.8+ (apenas para rodar a partir do código-fonte; o Tkinter já vem no instalador padrão do Windows)
- Permissão de Administrador (o programa pede pelo UAC, pois a leitura do SMART exige isso)
- Opcional: smartmontools, para o relatório SMART completo e a verificação de autenticidade

Não é necessário instalar nenhum pacote Python de terceiros.

## Como executar

A partir do código-fonte:

```bash
python Analisar_disco.pyw
```

Ou simplesmente execute o `Analisador de Disco.exe` já compilado.

Ao abrir, o programa esconde a janela de console, pede permissão de administrador, procura os discos e já executa um relatório SMART automaticamente.

## Gerando o executável

O projeto inclui um arquivo `.spec` do PyInstaller:

```bash
pip install pyinstaller
pyinstaller "Analisador_de_Disco.spec"
```

O resultado é um único `.exe` sem janela de console, que pede privilégios de administrador ao iniciar. O arquivo `warn-*.txt` gerado pelo PyInstaller lista apenas módulos de Linux/POSIX que não existem no Windows; esses avisos podem ser ignorados.

## Estrutura do projeto

| Arquivo | Função |
|---------|--------|
| `Analisar_disco.pyw` | Código-fonte principal (interface, análise de espaço, SMART, teste de capacidade) |
| `Analisador_de_Disco.spec` | Configuração de build do PyInstaller |
| `Analisador de Disco.exe` | Executável pronto para Windows |

## ⚠️ Avisos importantes

- **O teste de capacidade grava muitos dados.** Se o disco for falso, gravar além da capacidade real pode sobrescrever arquivos que já estão nele. **Faça backup do que for importante antes.**
- Um teste pequeno (por exemplo 1 GB) que passa **não prova** que o disco é original. Discos falsos costumam falhar só depois de ultrapassar a capacidade real. Para ter certeza, use "Todo o espaço livre".
- "Novo ou usado" e "original ou fake" são **estimativas** baseadas no SMART. Vendedores desonestos podem zerar o contador de horas, e adaptadores USB podem esconder ou alterar os dados do SMART.
- Nas funções de SMART e de análise de espaço o programa apenas lê os discos; somente o teste de capacidade grava dados, e apenas dentro de uma pasta temporária de teste.
