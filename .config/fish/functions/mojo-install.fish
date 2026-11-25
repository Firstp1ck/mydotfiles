# Installs the Mojo language using pip with a custom index and insecure host allowed
function mojo-install
  uv --native-tls pip install mojo \
    --extra-index-url https://modular.gateway.scarf.sh/simple/ \
    --allow-insecure-host files.pythonhosted.org
end