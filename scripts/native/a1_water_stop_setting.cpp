// Candidate-only setter/reload/snapshot guard; no hydrologic integration.
#include "System.h"
#include "Script.h"
#include <QCoreApplication>
#include <iostream>
#include <stdexcept>
struct WaterJacobianTestAccess {
 static void run(System& s) {
  s.InitializeSolver(false);
  if(s.SolverSettings.water_nr_state_tolerance!=1e-10)throw std::runtime_error("default changed");
  int accepted=0,rejected=0;
  for(const std::string& value:{"1e-10","1e-15","1e-16","1e-2","1e-15"}){
   if(!s.SetSystemSettingsObjectProperties("water_nr_state_tolerance",value,true))throw std::runtime_error("valid setting rejected");
   const double expected=std::stod(value);
   if(s.SolverSettings.water_nr_state_tolerance!=expected)throw std::runtime_error("setter mismatch");
   bool found=false;
   for(auto& settings:s.Settings){
    auto it=settings.GetVars()->find("water_nr_state_tolerance");
    if(it!=settings.GetVars()->end()){found=true;if(std::stod(it->second.GetProperty())!=expected)throw std::runtime_error("registered setting serialization mismatch");}
   }
   if(!found)throw std::runtime_error("registered setting missing");
   s.SetSystemSettings();
   if(s.SolverSettings.water_nr_state_tolerance!=expected)throw std::runtime_error("reload lost setting");
   if(s.toJsonObjectFull()["solver_settings"].toObject()["water_nr_state_tolerance"].toDouble()!=expected)throw std::runtime_error("snapshot lost setting");
   accepted++;
  }
  for(const std::string& value:{"0","-1e-15","nan","inf","1e-15junk","1e-17","0.1","","1e999","1e-15 "}){
   if(s.SetProperty("water_nr_state_tolerance",value))throw std::runtime_error("invalid direct value accepted");
   if(s.SolverSettings.water_nr_state_tolerance!=1e-15)throw std::runtime_error("rejection altered setting");
   if(s.SetSystemSettingsObjectProperties("water_nr_state_tolerance",value,true))throw std::runtime_error("template bypassed rejection");
   s.SetSystemSettings();
   if(s.SolverSettings.water_nr_state_tolerance!=1e-15)throw std::runtime_error("rejected text retained on reload");
   rejected++;
  }
  std::cout<<"RESULT {\"passed\":true,\"valid_cases\":"<<accepted<<",\"invalid_cases\":"<<rejected<<",\"hydrologic_steps\":0}\n";
 }
};
int main(int argc,char**argv){QCoreApplication app(argc,argv);if(argc!=4)return 2;try{System s;s.SetSilent(true);s.SetDefaultTemplatePath(argv[1]);s.SetWorkingFolder(argv[2]);Script script(argv[3],&s);if(!s.CreateFromScript(script,std::string(argv[1])+"settings.json"))return 3;WaterJacobianTestAccess::run(s);}catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}}
