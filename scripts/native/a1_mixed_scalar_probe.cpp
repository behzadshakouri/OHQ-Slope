// Mixed scalar static probe: established matrix protocol plus direct material metadata.
#include "System.h"
#include "Script.h"
#include <QCoreApplication>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
struct WaterJacobianTestAccess {
 static void run(System& s,const std::string& out,double relative) {
  s.InitializeSolver(false);
  auto X=s.GetStateVariables("Storage",Expression::timing::present,false);
  auto baseline=s.GetResiduals("Storage",X,false);
  auto Q=s.SolverTempVars.block_flux_scale;
  int n=X.size();std::vector<double> radius(n);
  std::ofstream state(out+"/state.txt");state<<std::setprecision(17)<<n<<" "<<s.dt()<<"\n";
  for(int i=0;i<n;++i){
   double past=s.blocks[i].GetVal("Storage",Expression::timing::past);
   bool limited=s.blocks[i].GetLimitedOutflow();
   double scale=limited?std::max(1.,std::abs(X[i])):std::max(1e-12,std::max(std::max(std::abs(X[i]),std::abs(past)),std::abs(s.dt())*Q[i]));
   radius[i]=relative*scale;
   state<<X[i]<<" "<<past<<" "<<baseline[i]<<" "<<Q[i]<<" "<<limited<<" "<<s.blocks[i].isrigid("Storage")<<" "<<s.blocks[i].GetVal("head",Expression::timing::present)<<" "<<radius[i]<<"\n";
  }
  state.close();
  if(n!=6 || s.links.size()!=3)throw std::runtime_error("scope requires three isolated mixed water/head pairs");
  std::ofstream material(out+"/material.txt");material<<std::setprecision(17)<<3<<"\n";
  for(int i=0;i<3;++i){
   int soil_probes=0,head_probes=0;
   for(auto* l:s.blocks[i].GetLinksTo())if(l->HasQuantity("aux_head"))soil_probes++;
   for(auto* l:s.blocks[i].GetLinksFrom())if(l->HasQuantity("aux_head"))soil_probes++;
   for(auto* l:s.blocks[i+3].GetLinksTo())if(l->HasQuantity("aux_coordinate") && l->HasQuantity("aux_water"))head_probes++;
   for(auto* l:s.blocks[i+3].GetLinksFrom())if(l->HasQuantity("aux_coordinate") && l->HasQuantity("aux_water"))head_probes++;
   material<<i<<" ";
   for(const char* q:{"physical_water","constitutive_water","pressure_head","Se","theta","conductivity_x","conductivity_y","water_content"})material<<s.blocks[i].GetVal(q,Expression::timing::present)<<" ";
   material<<s.blocks[i+3].GetVal("Storage",Expression::timing::present)<<" "<<s.links[i].GetVal("flow",Expression::timing::present)<<" "<<soil_probes<<" "<<head_probes<<"\n";
  }
  material.close();s.SolverSettings.water_jacobian_relative_step=relative;s.SolverSettings.full_water_jacobian=true;s.SolverSettings.colored_water_jacobian=false;
  auto J=s.WaterJacobian("Storage",X);
  std::ofstream matrix(out+"/matrix.txt");matrix<<std::setprecision(17)<<n<<" "<<s.dt()<<"\n";
  for(int i=0;i<n;++i){for(int j=0;j<n;++j){if(!std::isfinite(J(i,j)))throw std::runtime_error("nonfinite matrix");matrix<<J(i,j)<<" ";}matrix<<"\n";}matrix.close();
  std::ofstream samples(out+"/samples.txt");samples<<std::setprecision(17)<<n<<"\n";
  for(int col=0;col<n;++col){
   if(X[col]-radius[col]<0)throw std::runtime_error("scope requires central positive-state probes");
   auto plus=X,minus=X;plus[col]+=radius[col];minus[col]-=radius[col];
   auto fp=s.GetResiduals("Storage",plus,false);auto fm=s.GetResiduals("Storage",minus,false);
   samples<<radius[col]<<" "<<plus[col]<<" "<<minus[col]<<"\n";
   for(int i=0;i<n;++i)samples<<fp[i]<<" ";samples<<"\n";
   for(int i=0;i<n;++i)samples<<fm[i]<<" ";samples<<"\n";
  }samples.close();auto restored=s.GetResiduals("Storage",X,false);double error=0,state_error=0;
  for(int i=0;i<n;++i){error=std::max(error,std::abs(restored[i]-baseline[i]));state_error=std::max(state_error,std::abs(s.blocks[i].GetVal("Storage",Expression::timing::present)-X[i]));}
  std::cout<<std::setprecision(17)<<"RESULT {\"restore_residual\":"<<error<<",\"restore_state\":"<<state_error<<"}\n";
  if(error>1e-14 || state_error>1e-14)throw std::runtime_error("state/residual restoration failed");
 }
};
int main(int argc,char**argv){QCoreApplication app(argc,argv);if(argc!=6)return 2;try{System s;s.SetSilent(true);s.SetDefaultTemplatePath(argv[1]);s.SetWorkingFolder(argv[2]);Script script(argv[3],&s);if(!s.CreateFromScript(script,std::string(argv[1])+"settings.json"))return 3;WaterJacobianTestAccess::run(s,argv[4],std::stod(argv[5]));}catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}}
