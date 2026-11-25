# Installs the Mojo language from Modular's package index.
function mojo-install
  uv --native-tls pip install mojo \
    --extra-index-url https://modular.gateway.scarf.sh/simple/
end
