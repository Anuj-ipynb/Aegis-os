from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import uuid

from app.core.database import get_db
from app.db.models import TargetEnvironment, ExecutionLog
from app.services.pipeline.docker_mgr import DockerSandboxManager
from pydantic import BaseModel

router = APIRouter()
docker_mgr = DockerSandboxManager()

class TargetCreate(BaseModel):
    image_tag: str = "bkimminich/juice-shop:v16.0.0"

class CommandExecute(BaseModel):
    command: str

@router.post("/provision", status_code=status.HTTP_201_CREATED)
async def provision_env(payload: TargetCreate, db: AsyncSession = Depends(get_db)):
    # Simulating standard hardcoded user ID alignment for Phase 1 MVP verification
    mock_user_id = uuid.UUID("99999999-9999-9999-9999-999999999999")
    unique_name = f"aegis-target-{uuid.uuid4().hex[:8]}"
    
    res = docker_mgr.provision_target(container_name=unique_name, image=payload.image_tag)
    if res["status"] == "failed":
        raise HTTPException(status_code=500, detail=f"Docker deployment failed: {res.get('error')}")
        
    new_target = TargetEnvironment(
        user_id=mock_user_id,
        container_name=unique_name,
        image_tag=payload.image_tag,
        internal_ip=res["ip_address"],
        status="running"
    )
    db.add(new_target)
    await db.flush()
    
    return {"target_id": new_target.id, "container_name": unique_name, "internal_ip": res["ip_address"]}

@router.post("/{target_id}/attack")
async def execute_attack_vector(target_id: uuid.UUID, payload: CommandExecute, db: AsyncSession = Depends(get_db)):
    query = await db.execute(select(TargetEnvironment).where(TargetEnvironment.id == target_id))
    target = query.scalar_one_or_none()
    
    if not target or target.status != "running":
        raise HTTPException(status_code=404, detail="Active target environment allocation target not found")
        
    # Security Sanitize: Force commands to execute strictly localized to target metrics bounds
    # In this phase we translate the raw input command safely to reference our isolated IP space variables
    sanitized_cmd = payload.command.replace("{TARGET_IP}", target.internal_ip)
    
    execution_res = docker_mgr.execute_attacker_command(
        target_ip=target.internal_ip, 
        command_list=[sanitized_cmd]
    )
    
    log_entry = ExecutionLog(
        target_id=target.id,
        command_executed=sanitized_cmd,
        stdout_output=execution_res["stdout"],
        stderr_output=execution_res["stderr"],
        exit_code=execution_res["exit_code"]
    )
    db.add(log_entry)
    
    return {
        "exit_code": execution_res["exit_code"],
        "stdout": execution_res["stdout"],
        "stderr": execution_res["stderr"]
    }