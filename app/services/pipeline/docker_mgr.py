import docker
from docker.errors import APIError, NotFound

class DockerSandboxManager:
    def __init__(self):
        # Connected via local unix socket /var/run/docker.sock
        self.client = docker.from_env()
        self.network_name = "aegis-isolated-network"

    def _ensure_network(self):
        """Creates an isolated bridge network layer if it does not exist."""
        try:
            return self.client.networks.get(self.network_name)
        except NotFound:
            return self.client.networks.create(
                self.network_name,
                driver="bridge",
                internal=True, # Explicitly cuts off external internet exit nodes
                check_duplicate=True
            )

    def provision_target(self, container_name: str, image: str = "bkimminich/juice-shop:v16.0.0"):
        """Deploys a target application box within the network topology partition."""
        self._ensure_network()
        try:
            # Clean up old container occurrences cleanly if they persist
            try:
                old_container = self.client.containers.get(container_name)
                old_container.remove(force=True)
            except NotFound:
                pass

            container = self.client.containers.run(
                image=image,
                name=container_name,
                network=self.network_name,
                detach=True,
                restart_policy={"Name": "no"}
            )
            
            # Reload container definitions to register assigned internal network IP
            container.reload()
            ip_address = container.attrs['NetworkSettings']['Networks'][self.network_name]['IPAddress']
            return {"status": "running", "container_id": container.id, "ip_address": ip_address}
            
        except APIError as e:
            return {"status": "failed", "error": str(e)}

    def execute_attacker_command(self, target_ip: str, command_list: list) -> dict:
        """Spins up an ephemeral, specialized scanning container to execute tools against the target."""
        self._ensure_network()
        try:
            # We deploy an ephemeral alpine-security container directly into the shared network namespace
            container = self.client.containers.create(
                image="alpine:3.19",
                command=["sh", "-c", "apk add --no-cache curl nmap && " + " ".join(command_list)],
                network=self.network_name,
                detach=False
            )
            container.start()
            result = container.wait()
            
            stdout = container.logs(stdout=True, stderr=False).decode("utf-8")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8")
            
            container.remove() # Immediate teardown of volatile attacker environment
            
            return {
                "exit_code": result.get("StatusCode", -1),
                "stdout": stdout,
                "stderr": stderr
            }
        except APIError as e:
            return {"exit_code": -1, "stdout": "", "stderr": str(e)}

    def cleanup_target(self, container_name: str) -> bool:
        """Tears down container allocations cleanly."""
        try:
            container = self.client.containers.get(container_name)
            container.remove(force=True)
            return True
        except NotFound:
            return False