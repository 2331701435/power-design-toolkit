/** Cross-platform entry: host Python is only used for standard-library packaging. */
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const python=process.env.PYTHON||(process.platform==='win32'?'python':'python3');
const script=fileURLToPath(new URL('./bundle_runtime.py',import.meta.url));
const result=spawnSync(python,[script,...process.argv.slice(2)],{stdio:'inherit'});
if(result.error){console.error('Python 3.10+ is required for asset packaging. Set PYTHON to its executable path.');console.error(result.error.message)}
process.exit(result.status??1);
