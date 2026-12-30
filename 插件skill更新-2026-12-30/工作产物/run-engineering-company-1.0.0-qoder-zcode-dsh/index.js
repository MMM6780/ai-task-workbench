import { readFile, readdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.dirname(fileURLToPath(import.meta.url))
const skillsRoot = path.join(root, 'skills')
const packageJson = JSON.parse(await readFile(path.join(root, 'package.json'), 'utf8'))

export const name = packageJson.name

function parseFrontmatter(markdown) {
  const match = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)([\s\S]*)$/.exec(markdown)
  if (!match) throw new Error('SKILL.md is missing YAML frontmatter')

  const fields = {}
  for (const line of match[1].split(/\r?\n/)) {
    const separator = line.indexOf(':')
    if (separator === -1) continue
    const key = line.slice(0, separator).trim()
    let value = line.slice(separator + 1).trim()
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1)
    }
    fields[key] = value
  }

  if (!fields.name || !fields.description) {
    throw new Error('SKILL.md frontmatter requires name and description')
  }

  return { name: fields.name, description: fields.description, content: match[2].trim() }
}

async function readSkill(directoryName) {
  const directory = path.join(skillsRoot, directoryName)
  const markdown = await readFile(path.join(directory, 'SKILL.md'), 'utf8')
  return { directory, ...parseFrontmatter(markdown) }
}

export function apply(ctx) {
  return ctx.skills.registerProvider(() => ({
    name,
    async list() {
      const entries = await readdir(skillsRoot, { withFileTypes: true })
      const skills = await Promise.all(
        entries.filter((entry) => entry.isDirectory()).map((entry) => readSkill(entry.name))
      )

      return skills
        .sort((left, right) => left.name.localeCompare(right.name))
        .map((skill) => ({
          name: skill.name,
          description: skill.description,
          path: path.join(skill.directory, 'SKILL.md'),
          rank: 650,
          locator: { dir: skill.directory, name: skill.name },
          provider: name,
          source: 'bundled',
          resourceBase: { kind: 'directory', path: skill.directory },
        }))
    },
    async get(candidate) {
      if (candidate?.provider !== name || candidate.resourceBase?.kind !== 'directory') {
        return undefined
      }

      const directory = path.resolve(candidate.resourceBase.path)
      if (path.dirname(directory) !== path.resolve(skillsRoot)) return undefined

      const skill = await readSkill(path.basename(directory))
      if (skill.name !== candidate.name) return undefined

      return {
        ...candidate,
        content: skill.content,
        invocation: { modelInvocable: true, userInvocable: true },
      }
    },
  }))
}
