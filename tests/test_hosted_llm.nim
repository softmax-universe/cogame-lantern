## Retired provider credentials must never activate production inference.
include "../src/lantern/llm"

block:
  delEnv("COWORLD_LLM_ENDPOINT")
  putEnv("AWS_ENDPOINT_URL_BEDROCK_RUNTIME", "http://retired.invalid")
  putEnv("AWS_BEARER_TOKEN_BEDROCK", "retired-fixture-secret")
  putEnv("ANTHROPIC_API_KEY", "retired-fixture-secret")
  doAssert newLlmClient(PromptSelection()).disabled
  putEnv("COWORLD_LLM_ENDPOINT", "http://127.0.0.1:9100/")
  doAssert not newLlmClient(PromptSelection()).disabled
  doAssert newLlmClient(PromptSelection()).sidecarEndpoint == "http://127.0.0.1:9100"
  echo "Only an explicit native sidecar endpoint activates inference"

## Haiku 5.5 accepts no temperature but 1 through the hosted sidecar, which
## drops a temperature of 1 on Messages requests.
block:
  putEnv("COWORLD_LLM_ENDPOINT", "http://127.0.0.1:9100/")
  delEnv("COWORLD_LLM_TEMPERATURE")
  delEnv("COWORLD_LLM_MODEL")
  let client = newLlmClient(PromptSelection())
  doAssert client.temperature == 1.0
  doAssert client.model == "anthropic/claude-haiku-5.5"
  putEnv("COWORLD_LLM_TEMPERATURE", "0")
  doAssert newLlmClient(PromptSelection()).temperature == 0.0
  delEnv("COWORLD_LLM_TEMPERATURE")
  echo "The default hosted request uses Haiku 5.5 at temperature 1"
