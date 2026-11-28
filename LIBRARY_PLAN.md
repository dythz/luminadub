# Biblioteca de cursos — requisitos

- A unidade principal da Biblioteca é um curso.
- Cada curso tem uma apresentação própria, com capa, nome, progresso e ação para continuar.
- Módulos e subpastas mantêm a hierarquia original, sem misturar aulas de caminhos diferentes.
- Exemplo de caminho relativo: `Curso/Módulo/Submódulo/Aula.mp4`.
- A navegação permite identificar o caminho de uma aula e voltar ao curso ou módulo.
- O importador de pasta inteira preserva os caminhos relativos até a exportação.
- Referência recebida: currículo com módulos, aulas e indicadores de conclusão à esquerda do vídeo.

O motor de voz e a importação continuam sendo testados independentemente dessa mudança visual.

- Implementado: conclusão automática no fim da aula e marcação manual reversível.
- Implementado: progresso e posição salvos em data/playback.json, independente da porta local.
